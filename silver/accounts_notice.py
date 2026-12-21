"""Notices to administrators from silver: they name a source or file, never people or figures."""


def tell(title: str, message: str) -> None:
    from accounts.outbox import notify

    notify(title, f"{message} See the Data page.")
