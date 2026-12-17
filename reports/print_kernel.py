"""Turn report.html into a PDF with Selenium and ChromeDriver.

Usage: python -I print_kernel.py <folder with report.html>

Started by export.py as a separate process. A report can contain anything its author typed,
so before Chrome starts, Landlock limits this process and everything it starts to system
files and the given folder. It can only connect to ChromeDriver and Chrome themselves.
The PDF goes to standard output.
"""

import base64
import contextlib
import json
import os
import socket
import sys
import sysconfig

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gold"))
from sandbox import call, libc, restrict_files  # noqa: E402

CHROME, DRIVER = "/usr/bin/chromium", "/usr/bin/chromedriver"
PDF = {"printBackground": True, "preferCSSPageSize": True, "generateTaggedPDF": True}
PDF |= {f"margin{side}": 0 for side in ("Top", "Bottom", "Left", "Right")}
# Pages where something is bigger than its box, so part of it is cut off.
CLIPPED = """
return [...document.querySelectorAll(".page")].flatMap((page, index) =>
  [...page.querySelectorAll(".item")].some((item) =>
    item.scrollHeight > item.clientHeight + 3 || item.scrollWidth > item.clientWidth + 3)
  ? [index + 1] : []);
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main():
    folder = sys.argv[1]
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # anything Chrome prints goes to the log, not into the PDF
    driver_port, chrome_port = free_port(), free_port()

    with contextlib.suppress(OSError), open("/proc/self/oom_score_adj", "w") as file:
        file.write("1000")  # if the container runs out of memory, stop this first

    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.support.ui import WebDriverWait

    call(libc.prctl, 1, 9, 0, 0, 0)  # die with the process that started this one
    call(libc.prctl, 38, 1, 0, 0, 0)  # never gain rights
    libraries = {sysconfig.get_path(name) for name in ("stdlib", "platstdlib", "purelib")}
    restrict_files(
        [*libraries, "/usr", "/lib", "/lib64", "/etc", "/proc", "/sys", "/var/cache/fontconfig"],
        writable=[folder, "/dev"],
        ports=[driver_port, chrome_port],
    )

    options = webdriver.ChromeOptions()
    options.binary_location = CHROME
    for argument in (
        "--headless=new",
        "--no-sandbox",  # Chrome's own sandbox can't start in a container; Landlock replaces it
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--disable-extensions",
        "--disable-background-networking",
        "--no-first-run",
        "--proxy-server=http://127.0.0.1:9",  # nothing listens there, so nothing can load
        "--proxy-bypass-list=<-loopback>",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        f"--remote-debugging-port={chrome_port}",
        f"--user-data-dir={folder}/profile",
    ):
        options.add_argument(argument)
    service = Service(DRIVER, port=driver_port, log_output=f"{folder}/driver.log")
    driver = webdriver.Chrome(service=service, options=options)
    try:
        driver.execute_cdp_cmd("Emulation.setScriptExecutionDisabled", {"value": True})
        address = f"file://{folder}/report.html"
        driver.get(address)
        ready = "return document.readyState == 'complete' && document.fonts.status == 'loaded'"
        WebDriverWait(driver, 30).until(lambda chrome: chrome.execute_script(ready))
        if driver.current_url != address:
            raise RuntimeError("The report went to another page")
        with open(f"{folder}/clipped.json", "w", encoding="utf-8") as file:
            json.dump(driver.execute_script(CLIPPED), file)
        out.write(base64.b64decode(driver.execute_cdp_cmd("Page.printToPDF", PDF)["data"]))
        out.flush()
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
