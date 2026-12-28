"""Offline regression tests using synthetic records and manuscripts."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch as mock

from abstracts import audit, index, locate, normalized
from journal import extract, verification_mark
from library import base_id, entries, papers, patch, save
from render import build_cv, cv_data, web_data, web_text
from sync import record_verifications


BIB = """@Article{someone, author+an = {1=me}, groups={My publications archive}}
@Article{mine,
  title = {A {PDE} solver},
  author = {DUAN Junming and Smith, Alex},
  groups = {Math, My publications},
  arxiv = {2601.12345v1},
  file = {private.pdf},
  pubstate = {submitted},
  year = {2026},
  corresponding = {true},
  abstract = {Old abstract.},
}
@PhdThesis{thesis, groups={My publications}}
"""
FEED = {"2601.12345": ("2601.12345v2", "A PDE solver", "Online text.")}


class Publications(unittest.TestCase):
    def setUp(self):
        self.records = entries(BIB)
        self.p = self.records["mine"]
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.doc = self.root / "2026/test/Doc"
        self.doc.mkdir(parents=True)
        self.main = self.doc / "main.tex"
        self.main.write_text(r"\title{A PDE solver}\author{J. Duan}\begin{abstract}Local text.\end{abstract}")

    def compare(self, feed=FEED):
        with redirect_stdout(StringIO()):
            return audit([self.p], feed, self.root)

    def test_group_and_rendering(self):
        items = papers(self.records)
        self.assertEqual([e.key for e in items], ["mine"])
        self.assertEqual(base_id(self.p), "2601.12345")
        web, cv = web_data(items), cv_data(items)
        self.assertIn("Duan*, Junming", web)
        self.assertIn("Old abstract.", web)
        for private in ("submitted", "private.pdf", "groups"):
            self.assertNotIn(private, web)
        self.assertIn("submitted", cv)
        self.assertIn(r"\pubauthorselfstyle{Junming Duan\textsuperscript{*}}", cv)
        self.p["pubstate"] = "inpreparation"
        self.assertNotIn("abstract", web_data(items))
        self.assertNotIn("arxiv", web_data(items))

    def test_published_wins_and_reminds_again(self):
        published_bib = BIB.replace("submitted", "published")
        self.p = entries(published_bib)["mine"]
        with mock("abstracts.published", return_value="Journal version."):
            changed, notices = self.compare()
            self.assertEqual(notices, ["mine"])
            self.assertEqual(changed["mine"]["abstract"], "Journal version.")
            self.p = entries(patch(published_bib, entries(published_bib), changed))["mine"]
            self.assertEqual(self.compare(), ({}, ["mine"]))
            self.assertEqual(self.compare(feed={}), ({}, []))

    def test_preprint_replaces_the_single_abstract_on_agreement(self):
        self.assertEqual(self.compare(), ({}, []))
        self.main.write_text(self.main.read_text().replace("Local", "Online"))
        changed, notices = self.compare()
        self.assertFalse(notices)
        result = patch(BIB, self.records, changed)
        self.assertEqual(result, BIB.replace("Old abstract.", "Online text."))
        self.assertEqual(patch(result, entries(result), changed), result)

    def test_reminders_start_in_2025_without_changing_updates(self):
        self.p.update(pubstate="published", arxivdate="2023-03")
        for fields, remind in [({"year": "2024"}, False), ({"date": "2024-12"}, False),
                               ({"date": "2025-01"}, True)]:
            with self.subTest(fields=fields), mock("abstracts.published", return_value="Journal text."):
                self.p.update(fields)
                with redirect_stdout(StringIO()) as output:
                    changes, notices = audit([self.p], FEED, self.root, detail=True)
                self.assertEqual(changes["mine"]["abstract"], "Journal text.")
                self.assertEqual(notices, ["mine"] if remind else [])
                self.assertEqual("[提醒]" in output.getvalue(), remind)
                self.assertNotIn("主稿", output.getvalue())
                self.assertEqual("«" in output.getvalue(), remind)

    def test_no_publisher_or_arxiv(self):
        self.p["pubstate"] = "published"
        del self.p["file"]
        self.main.write_text(self.main.read_text().replace("Local", "Online"))
        self.assertEqual(self.compare(), ({}, []))
        del self.p["arxiv"], self.p["abstract"]
        self.assertEqual(self.compare()[0]["mine"]["abstract"], "Online text.")

    def test_ambiguous_and_manual_source(self):
        (self.doc / "second.tex").write_text(self.main.read_text())
        sources = index(self.root)
        with self.assertRaises(ValueError):
            locate(self.p, sources, self.root)
        self.p["texfile"] = str(self.main.relative_to(self.root))
        self.assertEqual(locate(self.p, sources, self.root)[1], "Local text.")

    def test_publisher_identification(self):
        text = "Elsevier 52 Duan\nhttps://doi.org/10.1234/test\nAbstract\n" + "Main text. " * 20 + "\n©"
        self.p.update(doi="10.1234/test", volume="52")
        self.assertEqual(extract(text, self.p, ""), ("Main text. " * 20).strip())
        for bad in ("Supplementary materials:\n" + text, text.replace("/test", "/test2")):
            with self.assertRaises(ValueError):
                extract(bad, self.p, "")

    def test_math(self):
        math = r"$H^{N_*+1}$ and $$O((R+T)^{-\delta})$$"
        self.assertEqual(web_text("{MHD} " + math), "MHD " + math)
        self.assertNotEqual(normalized(math), normalized(math.replace("-", "+")))

    def test_concurrent_edits(self):
        path = self.root / "references.bib"
        path.write_text("other edit")
        with redirect_stdout(StringIO()), self.assertRaises(ValueError):
            save(path, "new", original=BIB)
        self.assertEqual(path.read_text(), "other edit")

    def test_failed_compile_preserves_all_outputs(self):
        cv = self.root / "CV_en"
        web = self.root / "assets/pdf"
        cv.mkdir()
        web.mkdir(parents=True)
        files = [cv / "publication.tex", cv / "CV_en.pdf", web / "CV_en.pdf"]
        for path in files:
            path.write_bytes(b"previous version")
        with mock("render.CV", cv), mock("render.ROOT", self.root), mock("render.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stdout = b"XeLaTeX error"
            with self.assertRaisesRegex(ValueError, "XeLaTeX error"):
                build_cv([self.p])
        for path in files:
            self.assertEqual(path.read_bytes(), b"previous version")

    def test_only_arxiv_vs_publisher_can_notify(self):
        for status in ("preprint", "submitted", "accepted", "inpress", "inpreparation"):
            with self.subTest(status=status), redirect_stdout(StringIO()) as output:
                self.p["pubstate"] = status
                self.assertEqual(audit([self.p], FEED, self.root, True), ({}, []))
                self.assertNotIn("«", output.getvalue())
        self.p["pubstate"] = "published"
        with mock("abstracts.published", side_effect=ValueError("invalid pdf")):
            self.assertEqual(self.compare(), ({}, []))
        with mock("abstracts.published", return_value="Online text."):
            # Both the local manuscript and the BibTeX record differ from the journal.
            self.assertEqual(self.compare(), ({"mine": {"abstract": "Online text."}}, []))

    def test_verified_site_skips_pdf_but_still_compares_arxiv(self):
        pdf = self.root / "article.pdf"
        pdf.write_bytes(b"v1")
        self.p.update(pubstate="published", file=f":{pdf}:PDF", doi="10.1234/test")
        site = entries(web_data([self.p]), personal=False)
        verified = {}
        with redirect_stdout(StringIO()), mock("abstracts.published", return_value=self.p["abstract"]) as read:
            changes, notices = audit([self.p], FEED, self.root, website=site, verified=verified)
            read.assert_called_once()
            self.assertEqual(changes, {})
            self.assertEqual(notices, ["mine"])
            record_verifications([self.p], {}, verified, changes)
            self.assertEqual(changes, {})
            record_verifications([self.p], site, verified, changes)
            self.p.update(changes["mine"])
            self.assertTrue(self.p["abstractverified"].startswith("pdf-v1-"))
            self.assertNotIn("abstractverified", web_data([self.p]))
            read.reset_mock()
            self.assertEqual(audit([self.p], FEED, self.root, website=site), ({}, ["mine"]))
            read.assert_not_called()
            for field, value in [("abstract", "Edited."), ("doi", "10.1234/new")]:
                with mock.dict(self.p, {field: value}):
                    updated = entries(web_data([self.p]), personal=False)
                    audit([self.p], FEED, self.root, website=updated)
                    read.assert_called_once()
                    read.reset_mock()
            audit([self.p], FEED, self.root, website={"mine": {"abstract": "Edited."}})
            read.assert_called_once()
            read.reset_mock()
            pdf.write_bytes(b"new version")
            audit([self.p], FEED, self.root, website=site)
            read.assert_called_once()

    def test_manual_verification_is_explicit(self):
        self.p.update(pubstate="published", file="")
        site = entries(web_data([self.p]), personal=False)
        self.assertIsNone(verification_mark(self.p, self.p["abstract"]))
        self.p["abstractverified"] = verification_mark(self.p, self.p["abstract"], manual=True)
        with redirect_stdout(StringIO()), mock("abstracts.published") as read:
            self.assertEqual(audit([self.p], FEED, self.root, website=site), ({}, ["mine"]))
            read.assert_not_called()

    def test_siam_punctuation_updates_final_text_silently(self):
        self.p.update(year="2025", pubstate="published")
        online = "The scalar case, and a shock sensor-based Lax-Friedrichs flux."
        final = "The scalar case and a shock sensor--based Lax--Friedrichs flux."
        self.p["abstract"] = online
        feed = {"2601.12345": ("2601.12345v2", "A PDE solver", online)}
        with mock("abstracts.published", return_value=final), redirect_stdout(StringIO()) as output:
            self.assertEqual(audit([self.p], feed, self.root, True), ({"mine": {"abstract": final}}, []))
            self.assertNotIn("«", output.getvalue())
            self.assertNotIn("[提醒]", output.getvalue())

    def test_equivalent_typography(self):
        for a, b in [
            ("“High-order”  schemes,\nwith ﬂuxes.", r"\emph{High order} schemes with fluxes"),
            ("semi-discrete (1D)", "semidiscrete one-dimensional"),
            (r"$M \geqslant 2$", r"\(M ≥ 2\)"),
            (r"\[x_{i} \leq \left(1 + \delta\right)\]", r"$$x_i≤(1+δ)$$"),
            (r"cost 10\% and $P^{3}$", "cost 10% and $P^3$"),
        ]:
            with self.subTest(a=a):
                self.assertEqual(normalized(a), normalized(b))

    def test_relevant_differences(self):
        for a, b in [
            ("CFL 0.25", "CFL 0.025"), ("-2", "2"), ("10%", "10"),
            (r"$u_i \le 0$", "$u_i < 0$"), ("$a-b$", "$a+b$"),
            ("$x^{n+1}$", "$x^n+1$"), ("$u_i$", "$u_j$"),
            ("is stable", "is not stable"), ("1D", "2D"),
            ("semi-discrete", "fully discrete"), ("smooth data", "all data"),
        ]:
            with self.subTest(a=a):
                self.assertNotEqual(normalized(a), normalized(b))
