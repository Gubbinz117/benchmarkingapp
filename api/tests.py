import base64
import csv
import gzip
import io
import json
from datetime import timedelta
from urllib.parse import quote
from xml.etree import ElementTree

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from accounts.testing import SignedIn
from gold.models import Dataset, Notebook
from silver.models import Indicator, IndicatorValue

from . import views
from .models import Token

ROOT = "/api/odata/"
EDM = "{http://docs.oasis-open.org/odata/ns/edm}"


def save_dataset(
    owner, notebook="My work", name="Best & worst", rows="Fife,1.5\n,\n", columns=None
):
    columns = columns or [("Local authority", False), ("2024 value", True)]
    header = ",".join(column for column, _ in columns) + "\n"
    return Dataset.objects.create(
        notebook=Notebook.objects.get_or_create(owner=owner, name=notebook)[0],
        name=name,
        columns=[{"name": column, "number": number} for column, number in columns],
        row_count=rows.count("\n"),
        content=gzip.compress((header + rows).encode()),
        created_at=timezone.now(),
    )


class ApiTest(TestCase):
    """Uses a token, as a program would. Nobody is signed in."""

    def setUp(self):
        self.user = User.objects.create(username="Sam")
        self.token, self.text = Token.make(self.user, "test", 30)
        for council, year, value, family in (
            ("Fife", "2022-23", 1.0, "A"),
            ("Fife", "2023-24", 2.0, "A"),
            ("Moray", "2023-24", None, "B"),
            ("Angus", "2023-24", 3.0, ""),
        ):
            IndicatorValue.objects.create(
                source_row=1,
                price_basis="cash",
                code="X1",
                local_authority=council,
                year=year,
                value=value,
                family_group=family,
                is_latest=year == "2023-24",
            )

    def get(self, path="", token=None, **headers):
        headers = {"Authorization": f"Bearer {token or self.text}", **headers}
        return self.client.get(ROOT + path, headers=headers)

    def rows(self, path):
        response = self.get(path)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def councils(self, condition):
        found = self.rows(
            f"IndicatorValues?$select=local_authority,year&$filter={quote(condition)}"
        )
        return [f"{row['local_authority']} {row['year'][:4]}" for row in found]


class AccessTests(ApiTest):
    def test_needs_a_working_token(self):
        for path in ("", "$metadata", "IndicatorValues", "IndicatorValues/$count"):
            self.assertEqual(self.get(path).status_code, 200)
            refused = self.client.get(ROOT + path)
            self.assertEqual(refused.status_code, 401)
            self.assertIn("Basic", refused["WWW-Authenticate"])
            self.assertEqual(self.get(path, token="bma_wrong").status_code, 401)

    def test_basic_as_power_bi_sends_it(self):
        for pair in (f"Sam:{self.text}", f"{self.text}:"):
            basic = base64.b64encode(pair.encode()).decode()
            self.assertEqual(self.get(Authorization=f"Basic {basic}").status_code, 200)
        for wrong in ("Basic !", "Basic", "Other x", "Basic /w=="):
            self.assertEqual(self.get(Authorization=wrong).status_code, 401)

    def test_expired_or_turned_off(self):
        Token.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.get().status_code, 401)
        Token.objects.update(expires_at=timezone.now() + timedelta(days=1))
        self.assertEqual(self.get().status_code, 200)
        User.objects.update(is_active=False)
        self.assertEqual(self.get().status_code, 401)

    def test_a_token_only_works_for_the_api_and_reading(self):
        home = self.client.get("/", headers={"Authorization": f"Bearer {self.text}"})
        self.assertEqual(home.status_code, 302)
        headers = {"Authorization": f"Bearer {self.text}"}
        self.assertEqual(self.client.post(f"{ROOT}Indicators", headers=headers).status_code, 405)

    def test_a_wrong_token_isnt_rescued_by_being_signed_in(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(ROOT).status_code, 200)
        self.assertEqual(self.get(token="wrong").status_code, 401)

    @override_settings(REQUIRE_TWO_STEP=True)
    def test_required_two_step_applies_to_tokens(self):
        self.assertContains(self.get(), "two-step", status_code=403)

    def test_the_token_itself_isnt_kept(self):
        self.assertNotIn(self.text, str(Token.objects.values()))
        self.get()
        self.assertEqual(Token.objects.get().last_used_on, timezone.localdate())

    def test_people_only_see_their_own(self):
        other = User.objects.create(username="other")
        save_dataset(other, name="Secret")
        Indicator.objects.create(code="X1", title="Shared")
        Indicator.objects.create(code="X1", title="Theirs", owner=other)
        self.assertEqual([row["title"] for row in self.rows("Indicators")], ["Shared"])
        self.assertNotContains(self.get(), "Secret")
        self.assertEqual(self.get("My_work_Secret").status_code, 404)
        _, text = Token.make(other, "theirs", 30)
        self.assertContains(self.get("Indicators", token=text), "Theirs")
        self.assertEqual(self.get("My_work_Secret", token=text).status_code, 200)


class QueryTests(ApiTest):
    def test_filters(self):
        for condition, expected in {
            "local_authority eq 'Fife' and year ge '2023-24'": ["Fife 2023"],
            "value gt 1.5": ["Angus 2023", "Fife 2023"],
            "value mul 2 eq 4": ["Fife 2023"],
            "local_authority in ('Moray','Angus')": ["Angus 2023", "Moray 2023"],
            "is_latest eq false": ["Fife 2022"],
            "value eq null": ["Moray 2023"],
            "contains(local_authority,'or')": ["Moray 2023"],
            "startswith(local_authority,'An') or endswith(local_authority,'ay')": [
                "Angus 2023",
                "Moray 2023",
            ],
            "tolower(local_authority) eq 'fife' and length(year) eq 7": ["Fife 2022", "Fife 2023"],
            # Blanks count as different, and text is case-sensitive, as in OData.
            "value ne 2": ["Angus 2023", "Fife 2022", "Moray 2023"],
            "not (value gt 1.5)": ["Fife 2022", "Moray 2023"],
            "contains(local_authority,'FIFE')": [],
            "startswith(local_authority,'fife')": [],
            "endswith(local_authority,'FE')": [],
        }.items():
            with self.subTest(condition):
                self.assertEqual(self.councils(condition), expected)

    def test_nothing_outside_the_table_can_be_reached(self):
        IndicatorValue.objects.update(owner=self.user)
        for condition in (
            "owner eq 1",
            "owner/password ne 'x'",
            "owner__password ne 'x'",
            "startswith(owner/password,'p')",
            "owner/any(x:x/id eq 1)",
            "id eq 1",
            "matchesPattern(code,'(a+)+$')",
            "geo.length(code) eq 1",
            "value eq 1; drop table accounts_user",
            "nope eq 1",
            "value eq",
            "value",
            "code gt",
            "'",
            "not (" * 1200 + "value eq 1" + ")" * 1200,
            " or ".join(["value eq 1"] * 1200),
            "value eq 99999999999999999999999999",
        ):
            with self.subTest(condition[:60]):
                response = self.get(f"IndicatorValues?$filter={quote(condition)}")
                self.assertIn(response.status_code, (400, 501), response.content[:200])
                self.assertIn("message", response.json()["error"])
        for option in ("$orderby=owner/password", "$select=owner", "$top=-1", "$top=x", "$skip=²"):
            self.assertEqual(self.get(f"IndicatorValues?{option}").status_code, 400)
        for option in ("$expand=owner", "$apply=x", "$search=x"):
            self.assertEqual(self.get(f"IndicatorValues?{option}").status_code, 501)

    def test_sort_select_and_count(self):
        data = self.get("IndicatorValues?$orderby=value desc&$select=value,code&$top=2&$count=true")
        self.assertEqual(
            data.json(),
            {
                "@odata.context": f"http://testserver{ROOT}$metadata#IndicatorValues(value,code)",
                "@odata.count": 4,
                "value": [{"value": 3.0, "code": "X1"}, {"value": 2.0, "code": "X1"}],
            },
        )
        self.assertEqual(self.get("IndicatorValues/$count").content, b"4")
        self.assertEqual(self.get("IndicatorValues/$count?$filter=value gt 1").content, b"2")

    def test_pages_join_up(self):
        for start, total in (("IndicatorValues", 4), ("IndicatorValues?$top=3&$skip=1", 3)):
            url, seen, pages = ROOT + start, [], 0
            while url:
                headers = {"Authorization": f"Bearer {self.text}", "Prefer": "odata.maxpagesize=2"}
                page = self.client.get(url, headers=headers).json()
                self.assertLessEqual(len(page["value"]), 2)
                seen += [(row["local_authority"], row["year"]) for row in page["value"]]
                url, pages = page.get("@odata.nextLink"), pages + 1
            self.assertEqual((len(seen), len(set(seen)), pages), (total, total, 2))

    def test_the_servers_own_page_size(self):
        self.addCleanup(setattr, views, "PAGE_ROWS", views.PAGE_ROWS)
        views.PAGE_ROWS = 3
        page = self.get("IndicatorValues?$filter=code eq 'X1'&$top=4").json()
        self.assertEqual(len(page["value"]), 3)
        rest = self.client.get(
            page["@odata.nextLink"], headers={"Authorization": f"Bearer {self.text}"}
        ).json()
        self.assertEqual(len(rest["value"]), 1)
        self.assertNotIn("@odata.nextLink", rest)
        # XML and CSV aren't cut off.
        self.assertEqual(len(b"".join(self.get("IndicatorValues?$format=csv")).splitlines()), 5)


class FormatTests(ApiTest):
    def test_xml(self):
        IndicatorValue.objects.filter(value=3).update(family_group="<&\x01>")
        path = "IndicatorValues?$select=local_authority,value,is_latest,family_group&$count=true"
        response = self.get(path, Accept="application/xml")
        self.assertIn("application/xml", response["Content-Type"])
        root = ElementTree.fromstring(b"".join(response))
        self.assertEqual((root.get("table"), root.get("count")), ("IndicatorValues", "4"))
        first, last = root[0], root[-1]
        self.assertEqual([cell.text for cell in first], ["Angus", "3.0", "true", "<&>"])
        self.assertEqual(last.find("value").attrib.popitem()[1], "true")  # xsi:nil

    def test_csv(self):
        response = self.get("IndicatorValues?$select=local_authority,value&$format=csv&$top=3")
        self.assertIn("IndicatorValues.csv", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(b"".join(response).decode())))
        self.assertEqual(rows[:2], [["local_authority", "value"], ["Angus", "3.0"]])
        self.assertEqual(len(rows), 4)

    def test_choosing(self):
        for accept, kind in {
            "*/*": "json",
            "application/json;odata.metadata=minimal": "json",
            "text/csv": "csv",
            "text/html,application/xml;q=0.9": "json",
        }.items():
            response = self.get("IndicatorValues", Accept=accept)
            self.assertIn(kind, response["Content-Type"])
            self.assertEqual(response["OData-Version"], "4.0")
        self.assertEqual(self.get("IndicatorValues?$format=pdf").status_code, 406)

    def test_mistakes_are_found_before_a_download_starts(self):
        for kind in ("xml", "csv"):
            self.assertEqual(self.get(f"IndicatorValues?$format={kind}&$filter=x").status_code, 400)


class DatasetTests(ApiTest):
    def setUp(self):
        super().setUp()
        save_dataset(self.user)

    def test_rows_and_filters(self):
        self.assertEqual(
            self.rows("My_work_Best_worst"),
            [
                {"row_number": 1, "Local_authority": "Fife", "_2024_value": 1.5},
                {"row_number": 2, "Local_authority": None, "_2024_value": None},
            ],
        )
        found = self.rows("My_work_Best_worst?$filter=_2024_value gt 1&$select=Local_authority")
        self.assertEqual(found, [{"Local_authority": "Fife"}])
        self.assertEqual(self.get("My_work_Best_worst/$count").content, b"2")
        lines = b"".join(self.get("My_work_Best_worst?$format=csv")).splitlines()
        self.assertEqual(lines, [b"row_number,Local_authority,_2024_value", b"1,Fife,1.5", b"2,,"])

    def test_awkward_names(self):
        columns = [("pk", False), ("objects", False), ("a b", True), ("a-b", True), ("é", False)]
        save_dataset(self.user, "Indicators", "x", "p,o,1,inf,e\n", columns)
        save_dataset(self.user, "Indicators", "x.", "p,o,1,2,e\n", columns)
        save_dataset(self.user, "--", "(&)", "p,o,1,2,e\n", [*columns[:4], ("row_number", False)])
        row = {"row_number": 1, "pk": "p", "objects": "o", "a_b": 1.0, "a_b_2": "INF", "e": "e"}
        self.assertEqual(self.rows("Indicators_x?$filter=pk eq 'p' and objects eq 'o'"), [row])
        self.assertEqual(len(self.rows("Indicators_x_2")), 1)
        self.assertEqual(self.rows("Dataset")[0]["row_number_2"], 1)

    def test_metadata_matches_the_data(self):
        root = ElementTree.fromstring(self.get("$metadata").content)
        types = {kind.get("Name"): kind for kind in root.iter(f"{EDM}EntityType")}
        sets = [item.get("Name") for item in root.iter(f"{EDM}EntitySet")]
        self.assertEqual(sets, [item["name"] for item in self.get().json()["value"]])
        self.assertIn("My_work_Best_worst", sets)
        for name in ("IndicatorValues", "My_work_Best_worst"):
            properties = {
                item.get("Name"): item.get("Type")
                for item in types[f"{name}_row"].iter(f"{EDM}Property")
            }
            row = self.rows(name)[0]
            self.assertEqual(list(properties), list(row))
            self.assertFalse({"id", "owner", "source_row"} & set(properties))
            kinds = {"Edm.Double": float, "Edm.Int32": int, "Edm.Boolean": bool, "Edm.String": str}
            for column, value in row.items():
                if value is not None:
                    self.assertIs(type(value), kinds[properties[column]], column)


class TokenPageTests(SignedIn, TestCase):
    def test_make_use_and_delete(self):
        self.user.set_password("correct-horse-42")
        self.user.save()
        self.client.force_login(self.user)
        form = {"name": "Power BI", "days": "90"}
        # The password is asked for first, then the form carries on by itself.
        confirm = self.client.post("/connect/", form)
        self.assertRedirects(confirm, "/account/confirm/?next=/connect/")
        self.assertEqual(Token.objects.count(), 0)
        page = self.client.post(confirm.url, {"password": "correct-horse-42"})
        text = page.context["text"]
        self.assertContains(page, text)
        # Shown whole with a Copy button; "key" is a chart legend's swatch, under an inch wide.
        self.assertContains(page, f'<button type="button" data-copy="{text}">Copy</button>')
        self.assertNotContains(page, 'class="key"')
        self.assertNotContains(self.client.get("/connect/"), text)
        headers = {"Authorization": f"Bearer {text}"}
        self.client.logout()
        self.assertEqual(self.client.get(ROOT, headers=headers).status_code, 200)

        self.client.force_login(User.objects.create(username="other"))
        delete = f"/connect/{Token.objects.get().pk}/delete"
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(delete), "/connect/")
        self.assertEqual(self.client.get(ROOT, headers=headers).status_code, 401)

    def test_administrators_can_delete_someones(self):
        sam = User.objects.create(username="sam")
        Token.make(sam, "x", 30)
        self.assertContains(self.client.get(f"/people/{sam.pk}/"), "Delete API tokens (1)")
        self.client.post(f"/people/{sam.pk}/", {"action": "delete-tokens"})
        self.assertEqual(Token.objects.count(), 0)


class SourceTableTests(ApiTest):
    def test_a_source_table_has_only_its_own_columns(self):
        from silver.models import SourceTable, SourceValue

        table = SourceTable.objects.create(source="phs", key="phs.reviews", title="Reviews")
        SourceValue.objects.create(table=table, area="Fife", area_type="council", period="2024",
                                   lgbf_year="2024-25", measure="reviews", dims={"sex": "male"},
                                   value=5)  # fmt: skip
        rows = self.rows("phs_reviews?$filter=" + quote("period eq '2024' and value gt 1"))
        self.assertEqual(rows[0]["area"], "Fife")
        self.assertEqual(json.loads(rows[0]["dims"]), {"sex": "male"})
        self.assertNotIn("table", rows[0])
        for condition in ("table/title eq 'x'", "table eq 1", "table__key eq 'x'"):
            with self.subTest(condition):
                response = self.get("phs_reviews?$filter=" + quote(condition))
                self.assertIn(response.status_code, (400, 501))
