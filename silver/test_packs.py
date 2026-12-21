import copy
import json
from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.models import Outbox, User
from bronze import ingest as ingest_module
from bronze.sources import SOURCES

from . import checks, packs
from .models import IndicatorValue, MappingChoice, RulePack
from .test_checks import publish, rows

FIRST = json.loads((packs.BUILT_IN / "lgbf" / "1.json").read_bytes())
REAL_BUILT_IN = packs.built_in


def only_the_first_lgbf_pack(test):
    """These tests are about choosing packs, so they start from LGBF pack 1, whatever ships."""

    def first(source):
        found = REAL_BUILT_IN(source)
        return [item for item in found if item[0] == 1] if source == "lgbf" else found

    patcher = patch("silver.packs.built_in", side_effect=first)
    patcher.start()
    test.addCleanup(patcher.stop)


def pack(number, change=None):
    data = copy.deepcopy(FIRST)
    data["number"], data["why"] = number, f"Test pack {number}"
    if change:
        change(data)
    return json.dumps(data).encode()


class ValidateTests(TestCase):
    def test_the_built_in_packs_are_valid_and_the_newest_installs_itself(self):
        self.assertEqual(packs.validate(copy.deepcopy(FIRST))["number"], 1)
        newest = REAL_BUILT_IN("lgbf")[0][0]  # newest first
        self.assertEqual(packs.current("lgbf_real")["number"], newest)
        self.assertEqual(
            set(RulePack.objects.values_list("origin", flat=True).distinct()), {"built in"}
        )

    def test_only_the_allowed_shape_passes(self):
        def broken(change):
            data = copy.deepcopy(FIRST)
            change(data)
            with self.assertRaises(packs.PackError):
                packs.validate(data)

        broken(lambda d: d.update(code="import os"))
        broken(lambda d: d.update(number="2"))
        broken(lambda d: d["files"]["lgbf_real"]["columns"].update(password=["x"]))
        broken(lambda d: d["files"]["lgbf_real"]["columns"]["code"].append("<script>"))
        broken(lambda d: d["files"].update(other_file={}))
        broken(lambda d: d["councils"].update({"Fife": "Fyfe"}))
        broken(lambda d: d["files"]["lgbf_real"].update(resource_id="../../etc"))


@override_settings(NTFY_URL="https://ntfy.example/topic")
class ChoosingTests(TestCase):
    def setUp(self):
        only_the_first_lgbf_pack(self)
        for name, value in (("expected_indicators", 0),):
            patcher = patch.object(checks, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.admin = User.objects.create(username="admin", is_staff=True)
        self.assertTrue(publish(rows()).ok)

    def notices(self):
        return list(Outbox.objects.filter(kind="ntfy").values_list("subject", flat=True))

    def test_a_pack_that_changes_no_figures_is_used_by_itself(self):
        def more_names(data):
            data["files"]["lgbf_real"]["columns"]["value"].append("Indicator value")

        packs.consider("lgbf", 2, pack(2, more_names), "downloaded")
        self.assertEqual(packs.current("lgbf_real")["number"], 2)
        self.assertEqual(RulePack.objects.get(source="lgbf", number=1).state, RulePack.State.OLD)
        self.assertEqual(self.notices(), [])

    def test_a_pack_that_changes_figures_waits_for_an_administrator(self):
        def merge(data):  # say Angus is another spelling of Fife
            data["councils"]["Fife"].append("Angus")
            del data["councils"]["Angus"]

        waiting = packs.consider("lgbf", 2, pack(2, merge), "downloaded")
        self.assertEqual(waiting.state, RulePack.State.WAITING)
        self.assertIn("rows would go", waiting.reason)
        self.assertEqual(self.notices(), ["LGBF rules no. 2 wait for you"])
        self.assertEqual(packs.current("lgbf_real")["number"], 1)
        self.client.force_login(self.admin)
        page = self.client.get("/data/")
        self.assertContains(page, "LGBF rules no. 1")
        self.assertContains(page, "Waiting")
        self.client.post(f"/data/rules/{waiting.pk}", {"action": "use"})
        self.assertEqual(packs.current("lgbf_real")["number"], 2)
        # The checks still run: Angus is gone, so the new version is held back.
        self.assertEqual(IndicatorValue.objects.filter(local_authority="Angus").count(), 4)
        old = RulePack.objects.get(source="lgbf", number=1)
        self.client.post(f"/data/rules/{old.pk}", {"action": "use"})
        self.assertEqual(packs.current("lgbf_real")["number"], 1)

    def test_packs_that_cant_be_used_are_refused(self):
        def clash(data):  # LocalAuthority would be both code and council
            data["files"]["lgbf_real"]["columns"]["code"].append("LocalAuthority")

        refused = packs.consider("lgbf", 2, pack(2, clash), "downloaded")
        self.assertEqual(refused.state, RulePack.State.REFUSED)
        self.assertIn("can't read", refused.reason)
        too_new = packs.consider("lgbf", 3, pack(3, lambda d: d.update(engine=99)), "downloaded")
        self.assertIn("newer version of the app", too_new.reason)
        self.assertEqual(packs.current("lgbf_real")["number"], 1)

    def test_a_pack_an_older_app_refused_is_tried_again_after_an_update(self):
        content = pack(2)
        with patch("silver.packs.ENGINE", 0):
            self.assertEqual(
                packs.consider("lgbf", 2, content, "downloaded").state, RulePack.State.REFUSED
            )
        with patch("silver.packs.built_in", return_value=[(2, content)]):
            packs.forget_outgrown("lgbf")
            packs.consider_built_in("lgbf")
        self.assertEqual(packs.current("lgbf_real")["number"], 2)
        # One that still can't be used is refused once, not every time.
        RulePack.objects.filter(number=2).update(state=RulePack.State.REFUSED)
        with patch("silver.packs.built_in", return_value=[(2, content)]):
            packs.forget_outgrown("lgbf")
        self.assertTrue(RulePack.objects.filter(number=2).exists())

    def test_only_administrators_choose(self):
        waiting = packs.consider("lgbf", 2, pack(2, lambda d: d["councils"].pop("Angus")), "x")
        self.client.force_login(User.objects.create(username="someone"))
        self.assertEqual(
            self.client.post(f"/data/rules/{waiting.pk}", {"action": "use"}).status_code, 403
        )

    @override_settings(PACKS_REPO="owner/repo")
    def test_new_packs_come_from_github_releases(self):
        good, bad = pack(2), pack(3)

        def release(number, content_digest):
            asset = {
                "name": f"lgbf-{number}.json",
                "browser_download_url": f"https://github.com/a/{number}",
                "digest": f"sha256:{content_digest}",
            }
            return {"tag_name": f"pack-lgbf-{number}", "assets": [asset]}

        releases = [
            release(2, packs.digest(good)),
            release(3, "0" * 64),
            {"tag_name": "v1.0.0", "assets": []},
        ]
        answers = {"2": good, "3": bad}

        def github(url):
            return json.dumps(releases).encode() if "api.github" in url else answers[url[-1]]

        with patch.object(packs, "github", side_effect=github):
            found = packs.fetch_new("lgbf")
        self.assertEqual([p.state for p in found], ["active", "refused"])
        self.assertEqual(found[1].reason, "Its checksum is wrong")
        with self.assertRaises(packs.PackError):
            packs.github("https://example.com/pack.json")

    @override_settings(PACKS_REPO="")
    def test_updates_can_be_turned_off(self):
        with patch.object(packs, "github") as fetched:
            packs.update_all(fetch=True)
        fetched.assert_not_called()


class FileIdTests(TestCase):
    def test_a_file_with_a_new_id_is_found_by_its_name(self):
        real = SOURCES[0]
        moved = {
            "new-id": {"id": "new-id", "name": "LGBF Data Table Real", "url": "https://x/f.csv"}
        }
        resource, note = ingest_module.find_resource(real, moved)
        self.assertEqual(resource["id"], "new-id")
        self.assertIn("id on Spatial Hub changed", note)
        with self.assertRaises(LookupError):
            ingest_module.find_resource(real, {"other": {"id": "other", "name": "CPOP", "url": ""}})


class ForClaudeTests(TestCase):
    def test_a_choice_becomes_text_to_send(self):
        admin = User.objects.create(username="admin", is_staff=True)
        with patch.object(checks, "expected_indicators", return_value=0):
            publish(rows())
        MappingChoice.objects.create(
            source="lgbf_real", targets={"family_group": ""}, extras={}, ignored=[]
        )
        self.client.force_login(admin)
        page = self.client.get("/mapping/lgbf_real/")
        self.assertContains(page, "Please add this to the LGBF rule pack")
        self.assertContains(page, "family_group isn&#x27;t in this file any more")
