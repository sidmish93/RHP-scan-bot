import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from rhpbot import bot
from rhpbot.summary import has_business_section, summarize

HEAD = "Summary of the primary business of our Company"
ABOUT = "We manufacture trailer axles and suspension assemblies for commercial vehicles in India."


def business(text):
    return summarize(text).get("business", "")


class SummarySectionTests(unittest.TestCase):
    def test_the_next_industry_section_is_not_the_business(self):
        for heading in (
            "Summary of the industry in which our Company operates",
            "Summary of Industry in which our Company operates",
            "2. Summary of the industry",
        ):
            with self.subTest(heading=heading):
                text = f"{HEAD}\n{ABOUT}\n{heading}\nThe market is expected to grow at 9% by 2030.\n"
                self.assertEqual(business(text), ABOUT)

    def test_a_closing_pointer_does_not_reject_the_description(self):
        for pointer in (
            "For further details kindly refer to chapter titled “Our Business” beginning on page 121 of this Prospectus.",
            "For details, see “Industry Overview” beginning on page 120.",
            "For further details on our business and operations, please refer to the section titled “Our Business” "
            "beginning on page 195.",
        ):
            with self.subTest(pointer=pointer):
                self.assertEqual(business(f"{HEAD}\n{ABOUT}\n{pointer}\n"), ABOUT)

    def test_a_pointer_inside_the_description_drops_only_that_sentence(self):
        text = f"{HEAD}\n{ABOUT} For details, see “Our Business – Revenue” on page 197. We also export to 12 countries.\n"
        self.assertEqual(business(text), ABOUT + " We also export to 12 countries.")

    def test_the_heading_can_end_in_a_full_stop_or_name_a_subsidiary(self):
        self.assertEqual(business(f"{HEAD}.\n\n{ABOUT}\n"), ABOUT)
        self.assertEqual(business(f"{HEAD} and Pace Renewable Energies Private Limited\n\n{ABOUT}\n"), ABOUT)

    def test_a_heading_broken_across_lines_is_found(self):
        self.assertEqual(business(f"Summary of \nthe primary \nbusiness of \nthe \nCompany \n{ABOUT}\n"), ABOUT)

    def test_the_disclaimer_above_the_section_is_never_the_business(self):
        text = (
            "This summary should be read in conjunction with, and is qualified in its entirety by, the information "
            "in “Risk Factors”, “Our Business” and “The Offer” on pages 32, 182, 251, 106 and 457, respectively.\n"
            f"{HEAD}\nNot described here\n"
        )
        self.assertEqual(business(text), "")

    def test_an_inline_lettered_list_is_not_an_outline(self):
        sentence = (
            "Our company manufactures textile yarn in three verticals, consisting of: (a) Polyester yarn products; "
            "(b) Cotton yarn products; and (c) Yarns for technical textiles."
        )
        self.assertEqual(business(f"{HEAD}\n{sentence}\n"), sentence)

    def test_a_products_label_is_removed(self):
        text = f"1. Summary of the primary business\n(a) Business Overview - Products \n{ABOUT}\n(b) Industries Served\nOEMs.\n"
        self.assertEqual(business(text), ABOUT)

    def test_a_date_split_across_lines_keeps_its_day(self):
        text = f"{HEAD}\n\nWe make solar modules with a capacity of 3.8\n0\n \nGW as of \nJune\n \n30\n, 2025.\n"
        self.assertIn("3.80 GW as of June 30, 2025", business(text))

    def test_closing_sentence_is_complete_only_at_a_section_boundary(self):
        last = "Further, we also provide transportation services for dry bulk cargo"
        text = f"{HEAD}\n{ABOUT} {last}\n\n"
        self.assertEqual(business(text + "Summary of the Industry\nDemand grew rapidly."), f"{ABOUT} {last}.")
        self.assertEqual(business(text), ABOUT)

    def test_bank_summary_and_split_footnote(self):
        text = "Summary of the primary business of the Bank\nWe are a small finance bank serving rural customers."
        self.assertEqual(business(text), "We are a small finance bank serving rural customers.")
        split = (
            f"{HEAD}\nWe follow a consumer-\n\n"
            "3 According to the Report, digital-first means online sales.\n\n155\n"
            "centric approach across our brands.\n"
        )
        self.assertIn("consumercentric approach", business(split).replace("-", ""))

    def test_comparison_pointer_is_not_a_business_description(self):
        text = f"{HEAD}\n{ABOUT} For a comparison with our listed peers, see “Basis for Offer Price” on page 185."
        self.assertEqual(business(text), ABOUT)

    def test_page_footnote_requires_a_matching_marker(self):
        sentence = "We operate a chain of stores with a Retail Business Area25 of 180,000 square feet."
        text = f"{HEAD}\n{sentence}\n\n25 The total built-up area of a store as per the lease.\n\n293\n"
        self.assertEqual(business(text), sentence.replace("Area25", "Area"))
        self.assertIn("25 Indian stores", business(f"{HEAD}\n{ABOUT}\n\n25 Indian stores opened this year."))

    def test_an_abbreviation_does_not_end_the_text(self):
        long = "We build steel structures. " * 64
        text = f"{HEAD}\n{long}We are led by our Chairman, Mr. {'Ravikant ' * 20}Uppal and his team of engineers.\n"
        self.assertTrue(business(text).endswith("We build steel structures."))
        table = f"{HEAD}\n{ABOUT}\nS. \nNo. \nName of unit\n"
        self.assertEqual(business(table), ABOUT)

    def test_a_table_that_follows_the_description_is_left_out(self):
        for table in (
            "The table below presents a breakdown of revenue by segment.",
            "The break-up of loans given to new vehicles is as follows: (₹ in lakhs) Particulars 2024 2023 Total 9 8.",
        ):
            with self.subTest(table=table):
                self.assertEqual(business(f"{HEAD}\n{ABOUT} {table}\n"), ABOUT)


class BusinessChapterTests(unittest.TestCase):
    def test_the_overview_can_open_with_the_company_name_or_brand(self):
        for sentence in (
            "Urban Company operates a technology-driven, full-stack online services marketplace.",
            "Quadrant is a research oriented company, engaged in developing train control systems.",
            "Our brand “boAt” was ranked the largest brand in the personal audio category in India.",
        ):
            with self.subTest(sentence=sentence):
                text = f"OUR BUSINESS\nThis section has forward-looking statements.\nOVERVIEW \n{sentence} We sell online.\n"
                self.assertEqual(business(text), sentence + " We sell online.")

    def test_a_chart_note_under_the_overview_is_skipped(self):
        text = f"OUR BUSINESS\nOVERVIEW \n \n(As of June 30, 2025) \nNote 1: The area refers to the Saleable Area.\n{ABOUT}\n"
        self.assertEqual(business(text), ABOUT)

    def test_a_decimal_does_not_end_the_sentence(self):
        text = "OUR BUSINESS\nMarket leader\nWe provide merchant banking with a market share of 12.1%, based on offerings.\n"
        self.assertIn("12.1%, based on offerings.", business(text))

    def test_competitor_tables_and_quoted_chapters_are_not_the_section(self):
        for text in (
            "Name of the Company Business Overview \nServotech Limited \nThe company makes EV chargers in India.\n",
            "Particulars Description \nBusiness Overview Radiant Limited is unlisted. The company makes cables.\n",
            "INDUSTRY OVERVIEW\nOverview\nWe are told that the market is large.\n",
            "For details, see “Our Business – Overview” on page 187. We are required to keep a solvency ratio.\n",
        ):
            with self.subTest(text=text):
                self.assertFalse(has_business_section(text))


class PageSelectionTests(unittest.TestCase):
    def test_the_scan_passes_the_industry_chapter_and_reaches_the_business_chapter(self):
        pages = ["Cover"] * 12 + [
            "Objects. For details, see “Our Business – Overview” on page 18. We are required to hold capital.",
            "Name of the Company Business Overview \nServotech Limited \nThe company makes EV chargers.",
            "OUR BUSINESS\nThis section has forward-looking statements.",
            f"Overview \n{ABOUT}\n",
            "Our Strengths",
        ]
        reader = SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda page=page: page) for page in pages])
        with patch("pypdf.PdfReader", return_value=reader):
            text = bot._pdf_text(io.BytesIO(b"").getvalue(), full=True)
        self.assertNotIn("Servotech", text)
        self.assertEqual(business(text), ABOUT)


if __name__ == "__main__":
    unittest.main()
