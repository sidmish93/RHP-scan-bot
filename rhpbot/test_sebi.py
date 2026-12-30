import unittest
from unittest.mock import patch

from rhpbot import bot
from rhpbot.sebi import Filing, _company, _pdfs, kind_of, parse_listing

HTML = """
<tr role='row' class='odd'>
  <td>Nov 19, 2026</td>
  <td><a href="https://www.sebi.gov.in/filings/public-issues/nov-2026/chartered-speed-limited-addendum-to-the-drhp_1.html" title="Addendum">Chartered Speed Limited_Addendum to the DRHP</a></td>
</tr>
<tr>
  <td>Nov 17, 2026</td>
  <td><a href="https://www.sebi.gov.in/filings/public-issues/nov-2026/il-jin_2.html">IL JIN ELECTRONICS (INDIA) LIMITED - DRHP</a>
  <a href="https://www.sebi.gov.in/sebi_data/commondocs/nov-2026/IL_p.pdf">Draft Abridged Prospectus</a></td>
</tr>
<tr>
  <td>Nov 14, 2026</td>
  <td><a href="https://www.sebi.gov.in/filings/public-issues/nov-2026/rediff_3.html">Rediff com India Limited - UDRHP-I</a>
</tr>
<tr>
  <td>Nov 14, 2026</td>
  <td><a href="https://www.sebi.gov.in/filings/public-issues/nov-2026/mcl_4.html">Mahanadi Coalfields Limited - RHP</a></td>
</tr>
"""


class ListingTests(unittest.TestCase):
    def test_unlabelled_company_needs_an_actual_red_herring_cover(self):
        row = (
            '<tr><td>Aug 05, 2024</td><td><a href="https://www.sebi.gov.in/filings/public-issues/hero.html">'
            'Hero FinCorp Limited</a></td></tr>'
        )
        item, = parse_listing(row, include_unlabelled=True)
        self.assertEqual(item.kind, "UNVERIFIED")
        verified = bot._verify_cover(item, "Please scan this QR code\nDRAFT RED HERRING PROSPECTUS\nDated: July 31")
        self.assertEqual(verified.kind, "DRHP")
        with self.assertRaises(bot.NotProspectus):
            bot._verify_cover(item, "PROSPECTUS\nFor details, see the Red Herring Prospectus dated July 31.")
        with self.assertRaises(RuntimeError):
            bot._verify_cover(item, "")

    def test_unlabelled_filing_needs_full_heading_even_with_an_abridged_attachment(self):
        item = Filing("1", "UNVERIFIED", "Example Limited", "", "page", "small.pdf", "full.pdf")
        abridged = "DETAILS OF THE OFFER Type Fresh Issue Offer for Sale Total Offer Size Eligibility ₹100 million NIL ₹100 million"
        with (
            patch.object(bot, "_get", return_value=""),
            patch.object(bot, "_download", side_effect=[b"small", b"full", b"small", RuntimeError("offline")]),
            patch.object(bot, "_pdf_text", side_effect=[abridged, "UPDATED DRAFT RED HERRING PROSPECTUS", abridged]),
        ):
            text, files = bot._prepare(item)
            self.assertTrue(text.startswith("UDRHP · Example Limited"))
            self.assertEqual(files, [("Example Limited UDRHP abridged.pdf", b"small")])
            with self.assertRaises(RuntimeError):
                bot._prepare(item)

    def test_mislabelled_amendments_are_not_broadcast_or_retried(self):
        items = [Filing(str(i), "RHP", "Example Limited", "", "page", "", "full.pdf") for i in range(2)]
        state = {"seen": [], "primed": True, "recent": [], "chats": [-100123]}
        notices = [
            "NOTICE TO INVESTORS: CORRIGENDUM TO THE RED HERRING PROSPECTUS",
            "Please scan this QR Code to view this Addendum",
        ]
        with (
            patch.object(bot, "filings", return_value=items),
            patch.object(bot, "_get", return_value=""),
            patch.object(bot, "_download", return_value=b"pdf"),
            patch.object(bot, "_pdf_text", side_effect=notices),
            patch.object(bot, "_broadcast") as send,
        ):
            bot._poll("", state)
        send.assert_not_called()
        self.assertCountEqual(state["seen"], ["0", "1"])

    def test_company_name_from_listing_and_cover(self):
        self.assertEqual(_company("PhonePe Limited UDRHP - I"), "PhonePe Limited")
        self.assertEqual(_company("Zepto Limited - UDRHP1 Zepto Limited"), "Zepto Limited")
        self.assertEqual(_company("Shreeji Shipping Global Limited Limited"), "Shreeji Shipping Global Limited")
        cover = "SILVER CONSUMER ELECTRICALS LIMITED\nCORPORATE IDENTITY NUMBER: U46539GJ2021PLC122633"
        self.assertEqual(bot._cover_company("Silver Consumers Electricals Limited", cover),
                         "SILVER CONSUMER ELECTRICALS LIMITED")
        self.assertEqual(bot._cover_company("Hexaware Technologies", "HEXAWARE TECHNOLOGIES LIMITED Corporate Identity Number:"),
                         "Hexaware Technologies Limited")
        self.assertEqual(bot._cover_company("Another Company Limited", cover), "Another Company Limited")

    def test_business_only_abridged_and_failed_full_download_stays_unseen(self):
        item = Filing("new", "RHP", "Example Limited", "", "page", "small.pdf", "full.pdf")
        state = {"seen": [], "primed": True, "recent": [], "chats": [-100123]}
        text = "Summary of the primary business We are a provider of air freight forwarding services."
        with (
            patch.object(bot, "filings", return_value=[item]),
            patch.object(bot, "_get", return_value=""),
            patch.object(bot, "_download", side_effect=[b"abridged", ValueError("download was incomplete")]),
            patch.object(bot, "_pdf_text", return_value=text),
            patch.object(bot, "_broadcast") as send,
        ):
            bot._poll("", state)
        send.assert_not_called()
        self.assertNotIn(item.id, state["seen"])

    def test_keeps_prospectuses_and_drops_addenda(self):
        items = parse_listing(HTML)
        kinds = [(item.company, item.kind, item.filed) for item in items]
        self.assertEqual(
            kinds,
            [
                ("IL JIN ELECTRONICS (INDIA) LIMITED", "DRHP", "17 Nov 2026"),
                ("Rediff com India Limited", "UDRHP", "14 Nov 2026"),
                ("Mahanadi Coalfields Limited", "RHP", "14 Nov 2026"),
            ],
        )
        self.assertTrue(items[0].abridged.endswith("_p.pdf"))
        self.assertIsNone(kind_of("SFC Environmental Technologies Ltd - Addendum to RHP"))
        self.assertIsNone(kind_of("Ideaforge Technology Limited - Corigendum to RHP"))

    def test_a_spelled_out_prospectus_title_keeps_the_company_name(self):
        self.assertEqual(
            _company("Shriram Food Industry Limited - Red Herring Prospectus Shriram Food Industry Limited"),
            "Shriram Food Industry Limited",
        )
        self.assertEqual(_company("S G Encon Limited S G Encon Limited"), "S G Encon Limited")
        self.assertEqual(
            bot._cover_company(
                "S G Encon Limited",
                "S. G. ENCON LIMITED (Formerly known as S. G. Encon Private Limited) CORPORATE IDENTITY NUMBER: U45208HR2008PLC037614",
            ),
            "S. G. Encon Limited",
        )

    def test_a_later_listing_page_with_single_quoted_links_is_read(self):
        html = """
        <tr><td>Oct 05, 2026</td>
        <td><a href='https://www.sebi.gov.in/filings/public-issues/oct-2026/inox-air-products-limited-drhp_105024.html'
        title="Inox Air Products Limited- DRHP">Inox Air Products Limited- DRHP</a></td></tr>
        """
        items = parse_listing(html)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].company, "Inox Air Products Limited")
        self.assertTrue(items[0].page.endswith("inox-air-products-limited-drhp_105024.html"))

    def test_a_prospectus_link_can_contain_spaces(self):
        abridged, full = _pdfs(
            '<a href="https://www.sebi.gov.in/sebi_data/commondocs/dec-2026/'
            'Integris Medtech Limited-p_p.PDF">Abridged</a>'
            '<a href="https://www.sebi.gov.in/sebi_data/attachdocs/dec-2026/1796106339237.PDF">RHP</a>'
        )
        self.assertIn("Integris Medtech Limited-p_p.PDF", abridged)
        self.assertTrue(full.endswith("1796106339237.PDF"))

    def test_an_older_page_can_embed_the_prospectus_path(self):
        _, full = _pdfs('<iframe src="../../../web/?file=/sebi_data/attachdocs/jul-2021/1625733194227.pdf">')
        self.assertEqual(full, "https://www.sebi.gov.in/sebi_data/attachdocs/jul-2021/1625733194227.pdf")


if __name__ == "__main__":
    unittest.main()
