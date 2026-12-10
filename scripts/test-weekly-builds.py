import runpy
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

digest = runpy.run_path(str(Path(__file__).with_name("weekly-builds.py")))
issue, send = digest["issue"], digest["send"]


class WeeklyBuildsTest(unittest.TestCase):
    def test_previous_calendar_week_across_years(self):
        dates = ["2026-12-27", "2026-12-28", "2027-01-03", "2027-01-04"]
        builds = [{"title": day, "date_published": day + "T00:00:00Z",
                   "url": "https://example.org/" + day, "summary": "A < B"} for day in dates]
        monday = date(2026, 12, 28)
        html = issue(builds, monday)["html"]
        self.assertNotIn(dates[0], html)
        self.assertNotIn(dates[-1], html)
        self.assertLess(html.index(dates[2]), html.index(dates[1]))
        self.assertIn("A &lt; B", html)
        self.assertIn("{{{RESEND_UNSUBSCRIBE_URL}}}", html)
        self.assertIsNone(issue([], monday))

    def test_retry_after_lost_send_response(self):
        payload = {"name": "Weekly issue"}
        draft = {"id": "abc", "name": payload["name"], "status": "draft", "segment_id": "weekly"}
        empty = {"has_more": False, "data": []}
        api = Mock(side_effect=[empty, {"id": "abc"}, TimeoutError(),
                                {**empty, "data": [{**draft, "status": "sent"}]}])
        with patch.dict(send.__globals__, resend=api):
            with self.assertRaises(TimeoutError):
                send(payload, "weekly", "sender")
            send(payload, "weekly", "sender")
        writes = [args for args, _ in api.call_args_list if len(args) == 2]
        self.assertEqual(writes, [("/broadcasts", {**payload, "segment_id": "weekly", "from": "sender"}),
                                  ("/broadcasts/abc/send", {})])

    def test_review_layouts_preserve_content_and_use_role_specific_images(self):
        icon = "https://example.org/studio.png"
        brand = "https://example.org/brand.png"
        photo = "https://example.org/hero.jpg"
        item = {"title": "A & B", "summary": "X < Y", "url": "https://example.org/build",
                "date_published": "2026-12-28", "image": photo,
                "_studio": {"app_name": "Demo", "assets": {"hero_url": photo, "logo_url": brand}}}
        for design in ("edition", "directory", "gallery"):
            with self.subTest(design=design):
                body = issue([item], date(2026, 12, 28), design, icon)["html"]
                for text in [icon, brand if design == "directory" else photo,
                             "A &amp; B", "X &lt; Y", "{{{RESEND_UNSUBSCRIBE_URL}}}"]:
                    self.assertIn(text, body)
                bare = {**item, "_studio": {}, "image": None}
                body = issue([bare], date(2026, 12, 28), design, icon)["html"]
                self.assertNotIn('src=""', body)
                self.assertIn("A &amp; B", body)

    def test_resume_existing_draft_on_later_page(self):
        other = {"id": "older", "name": "Different", "segment_id": "weekly"}
        draft = {"id": "draft", "name": "Weekly issue", "segment_id": "weekly", "status": "draft"}
        api = Mock(side_effect=[{"has_more": True, "data": [other]}, {"has_more": False, "data": [draft]}, {}])
        with patch.dict(send.__globals__, resend=api):
            send({"name": "Weekly issue"}, "weekly", "sender")
        self.assertEqual(api.call_args_list[1].args, ("/broadcasts?limit=100&after=older",))
        self.assertEqual(api.call_args_list[2].args, ("/broadcasts/draft/send", {}))


if __name__ == "__main__":
    unittest.main()
