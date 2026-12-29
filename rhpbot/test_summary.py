import unittest

from rhpbot.summary import _bank_name, _bankers, _sellers, needs_full_prospectus, prefer_fields, render, summarize

COVER = """
NAME OF OUR PROMOTER: AMBER ENTERPRISES INDIA LIMITED
DETAILS OF ISSUE TO THE PUBLIC
TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY
Fresh Issue Up to [●] Equity Shares aggregating up to ₹2,50,000.00 lakhs
Not applicable Up to [●] Equity Shares aggregating up to ₹2,50,000.00 lakhs
The Issue is being made pursuant to Regulation 6(2)
BOOK RUNNING LEAD MANAGERS
NAME OF BRLM AND LOGO CONTACT PERSON E-MAIL AND TELEPHONE
Motilal Oswal Investment Advisors Limited Ronak Shah E-mail: iljin.ipo@motilaloswal.com
Axis Capital Limited Simran Gadh E-mail: iljin.ipo@axiscap.in
Jefferies India Private Limited Nidhi Rana E-mail: ILJIN.IPO@jefferies.com
REGISTRAR TO THE ISSUE
Pre-IPO Placement of Specified Securities, aggregating up to ₹50,000.00 lakhs
IN THE NATURE OF DRAFT ABRIDGED PROSPECTUS
We are one of the leading electronics manufacturers in India.
Objects of the Issue
1. Repayment and prepayment of certain outstanding borrowings 1,63,600.00
2. Purchase of certain plant and machinery 18,900.00
Total Net Proceeds
"""

PLACEHOLDER = """
THE PROMOTERS OF OUR COMPANY ARE CARLSBERG A/S AND SOUTH ASIAN BREWERIES PTE. LTD
DETAILS OF THE OFFER TO THE PUBLIC
TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY AND RESERVATION
Offer for Sale Not applicable Offer for Sale of up to 86,418,887 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million Up to 86,418,887 Equity Shares of face value of ₹1 each aggregating up to ₹ [●] million
The Offer is being made pursuant to Regulation 6(1)
DETAILS OF THE OFFER FOR SALE
South Asian Breweries Pte. Ltd Promoter Selling Shareholder Up to 86,418,887 Equity Shares
BOOK RUNNING LEAD MANAGERS
Kotak Mahindra Capital Company Limited Ganesh Rane E-mail: carlsberg.ipo@kotak.com
Citigroup Global Markets India Private Limited Sivamsa Pingali E-mail: carlsbergindia.ipo@citi.com
J.P. Morgan India Private Limited Darshil Mehta E-mail: carlsberg_India_IPO@jpmorgan.com
REGISTRAR TO THE OFFER
"""


class SummaryTests(unittest.TestCase):
    def test_cover_fields(self):
        fields = summarize(COVER)
        self.assertEqual(fields["fresh"], "₹2,500 crore")
        self.assertEqual(fields["ofs"], "none")
        self.assertEqual(fields["total"], "₹2,500 crore")
        self.assertNotIn("pre_ipo", fields)
        self.assertNotIn("promoter", fields)
        self.assertIn("Axis Capital Limited", fields["bankers"])
        self.assertEqual(fields["sellers"], "none")
        self.assertNotIn("objects", fields)

    def test_selling_shareholders(self):
        text = COVER.replace("Not applicable", "aggregating up to ₹10,000.00 lakhs")
        text += " Alpha Capital (the Selling Shareholder) and Beta Ltd (the Selling Shareholder)"
        fields = summarize(text)
        self.assertIn("Alpha Capital", fields["sellers"])
        self.assertNotEqual(fields["ofs"], "none")

    def test_price_clause_and_plain_selling_shareholder(self):
        text = """
        OUR PROMOTER: RELIANCE INDUSTRIES LIMITED
        DETAILS OF THE ISSUE TO THE PUBLIC
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY
        Fresh Issue Up to 270,000,000 Equity Shares of face value of ₹10 each for cash at a price of ₹[●] each aggregating up to ₹[●] million
        Not applicable Up to 270,000,000 Equity Shares of face value of ₹10 each aggregating up to ₹[●] million
        The Issue is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "up to 270,000,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million")
        self.assertEqual(fields["ofs"], "none")
        self.assertEqual(fields["sellers"], "none")
        self.assertNotIn("promoter", fields)

    def test_rupee_sign_printed_after_the_figure(self):
        text = """
        DETAILS OF THE ISSUE TO THE PUBLIC
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY
        Fresh Issue Up to 7,000,000 Equity Shares of face value of 10₹ each aggregating up to [●]₹ million
        Not applicable
        Up to 7,000,000 Equity Shares of face value of 10₹ each aggregating up to [●]₹ million
        The Issue is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "up to 7,000,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million")
        self.assertEqual(fields["ofs"], "none")
        self.assertEqual(fields["total"], "up to 7,000,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million")
        self.assertEqual(fields["sellers"], "none")
        self.assertFalse(needs_full_prospectus({
            "fresh": fields["fresh"],
            "ofs": fields["ofs"],
            "total": fields["total"],
            "bankers": "Nirbhay Capital Services Private Limited",
            "sellers": "none",
            "business": "We are a manufacturer of printed paper-based products with an operating history of over one and a half decades.",
        }))

    def test_total_can_be_a_bare_rupee_amount(self):
        text = """
        DETAILS OF THE OFFER
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY
        Fresh issue of up to [●] equity shares of face value ₹5 each aggregating up to ₹5,250.00 million
        Offer for sale of up to [●] equity shares of face value ₹5 each aggregating up to ₹2,000.00 million
        Up to ₹7,250.00 million
        The Offer is being made pursuant to Regulation 6(2)
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹525 crore, face value ₹5")
        self.assertEqual(fields["ofs"], "₹200 crore, face value ₹5")
        self.assertEqual(fields["total"], "₹725 crore, face value ₹5")

    def test_placeholder_cells_can_omit_the_unit_until_the_total(self):
        text = """
        DETAILS OF THE OFFER
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY
        Up to 57,94,480 Equity Shares of face value of ₹10 each aggregating up to ₹ [●]
        Offer for sale of up to 24,83,360 Equity Shares of face value of ₹10 each aggregating up to ₹ [●]
        Up to 82,77,840 Equity Shares of face value of ₹10 each aggregating up to ₹ [●] Lakhs
        The Offer is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertIn("57,94,480", fields["fresh"])
        self.assertIn("24,83,360", fields["ofs"])
        self.assertIn("82,77,840", fields["total"])
        self.assertIn("lakhs", fields["fresh"])

    def test_upto_and_public_issue_heading(self):
        text = """
        DETAILS OF THE PUBLIC ISSUE
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY
        Fresh Issue Upto 60,00,000 Equity Shares of face value of ₹ 10 each aggregating upto ₹ [●] lakhs
        Not Applicable
        Upto 60,00,000 Equity Shares of face value of ₹ 10 each aggregating upto ₹ [●] lakhs
        The Issue is being made pursuant to Regulation 6(1)
        DETAILS OF THE OFFER FOR SALE
        Not Applicable
        """
        fields = summarize(text)
        self.assertIn("60,00,000", fields["fresh"])
        self.assertEqual(fields["ofs"], "none")
        self.assertIn("60,00,000", fields["total"])
        self.assertEqual(fields["sellers"], "none")

    def test_nil_offer_and_starred_placeholder(self):
        text = """
        DETAILS OF THE ISSUE
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY
        Fresh issue of up to 14,300,000 Equity Shares of face value of ₹ 10/- each aggregating up to ₹ [●]* million.
        NIL
        Up to 14,300,000 Equity Shares of face value of ₹ 10/- each aggregating up to ₹ [●]* million.
        The Issue is being made in accordance with Regulation 6(1)
        """
        fields = summarize(text)
        self.assertIn("14,300,000", fields["fresh"])
        self.assertEqual(fields["ofs"], "none")
        self.assertIn("14,300,000", fields["total"])

    def test_private_use_placeholder_and_share_count_without_the_word_shares(self):
        text = """
        DETAILS OF OFFER TO THE PUBLIC
        TYPE FRESH ISSUE OFFER FOR SALE TOTAL OFFER SIZE ELIGIBILITY
        Up to 1,07,41,149 Equity Shares of face value of ₹ 10 each aggregating up to ₹[] lakhs
        Up to 26,86,851 Equity Shares of face value of ₹ 10 each aggregating up to ₹[] lakhs
        Up to 1,34,28,000 Equity Shares of face value of ₹ 10 each aggregating up to ₹[] lakhs
        The Offer is being made pursuant to Regulation 6(1)
        DETAILS OF THE SELLING SHAREHOLDER
        VVJ Enterprise Private Limited (previously known as J J Jindal Infin Private Limited) Promoter Group Selling Shareholder 26,86,851 2.55
        """
        fields = summarize(text)
        self.assertIn("1,07,41,149", fields["fresh"])
        self.assertIn("26,86,851", fields["ofs"])
        self.assertIn("VVJ Enterprise Private Limited", fields["sellers"])

    def test_seller_table_can_omit_the_selling_shareholder_label(self):
        names = _sellers(
            "DETAILS OF THE PROMOTER SELLING SHAREHOLDERS, OFFER FOR SALE "
            "Ranks Fiscals Private Limited Promoter 10,00,000 160.54 "
            "Kanishk Goyal Promoter 2,50,000 125.56"
        )
        self.assertEqual(
            names,
            [
                "Ranks Fiscals Private Limited (10,00,000 shares)",
                "Kanishk Goyal (2,50,000 shares)",
            ],
        )

    def test_incomplete_issue_table_needs_the_full_prospectus(self):
        self.assertTrue(needs_full_prospectus({
            "fresh": "none",
            "bankers": "Nirbhay Capital Services Private Limited",
            "business": "We are a manufacturer of printed paper-based products with an operating history of over one and a half decades.",
        }))

    def test_seller_without_a_promoter_label_and_a_rupee_amount(self):
        names = _sellers(
            "Alok Kumar Singh Selling Shareholder Up to 63,762,500 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million "
            "Negligible Rahul Anand Promoter Selling Shareholder [●] Equity Shares of face value of ₹10 each aggregating up to ₹1,510.00 million"
        )
        self.assertEqual(
            names,
            [
                "Alok Kumar Singh (up to 63,762,500 shares)",
                "Rahul Anand (₹151 crore)",
            ],
        )

    def test_total_uses_aggregating_to(self):
        text = """
        DETAILS OF THE OFFER TO THE PUBLIC
        TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY
        Fresh Issue and Offer for Sale Up to [●] Equity Shares of face value of ₹1 each aggregating up to ₹3,200.00 million
        Up to [●] Equity Shares of face value of ₹1 each aggregating up to ₹2,320.00 million
        Up to [●] Equity Shares of face value of ₹1 each aggregating to ₹5,520.00 million
        The Offer is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹320 crore, face value ₹1")
        self.assertEqual(fields["ofs"], "₹232 crore, face value ₹1")
        self.assertEqual(fields["total"], "₹552 crore, face value ₹1")

    def test_fund_name_keeps_the_manager_in_brackets(self):
        text = """
        NAME OF THE SELLING SHAREHOLDERS (IN ₹)^
        Ankit Virendra Gupta Promoter Selling Shareholder Up to 6,000,000 Equity Shares bearing face value of ₹2 each aggregating to ₹[●] million Negligible
        Negen Tech Opportunities Angel Fund (represented by its investment manager, Negen Capital Services Private Limited) Investor Selling Shareholder Up to 6,468,315 Equity Shares bearing face value of ₹2 each aggregating to ₹[●] million 13.18#
        Peak XV Partners Investments V (Formerly known as SCI Investments V) Investor Selling Shareholder Up to 17,611,820 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million 6.31
        """
        names = _sellers(text)
        self.assertEqual(
            names,
            [
                "Ankit Virendra Gupta (up to 6,000,000 shares)",
                "Negen Tech Opportunities Angel Fund (represented by its investment manager, Negen Capital Services Private Limited) (up to 6,468,315 shares)",
                "Peak XV Partners Investments V (Formerly known as SCI Investments V) (up to 17,611,820 shares)",
            ],
        )

    def test_selling_shareholder_table_includes_trusts_people_and_investors(self):
        text = """
        NAME OF THE SELLING SHAREHOLDERS TYPE OF SELLING SHAREHOLDER
        Shree Hari Trust Promoter Selling Shareholder Up to 2,700,000 Equity Shares of face value of ₹1 each
        Dhirajkumar Savjibhai Vasoya Promoter Group Selling Shareholder Up to 2,000,000 Equity Shares of face value of ₹1 each
        Samara Capital Markets Holding Limited Investor Selling Shareholder Up to 6,479,063 Equity Shares of face value of ₹1 each
        Kotak Pre-IPO Opportunities Fund Investor Selling Shareholder Up to 1,307,875 Equity Shares of face value of ₹1 each
        NHPEA Sparkle Holding B.V. Investor Selling Shareholder Up to 1,335,178 Equity Shares of face value of ₹1 each
        Each of the Selling Shareholders accepts responsibility
        """
        names = _sellers(text)
        self.assertEqual(
            names,
            [
                "Shree Hari Trust (up to 2,700,000 shares)",
                "Dhirajkumar Savjibhai Vasoya (up to 2,000,000 shares)",
                "Samara Capital Markets Holding Limited (up to 6,479,063 shares)",
                "Kotak Pre-IPO Opportunities Fund (up to 1,307,875 shares)",
                "NHPEA Sparkle Holding B.V. (up to 1,335,178 shares)",
            ],
        )

    def test_placeholder_offer_for_sale_keeps_the_share_count(self):
        fields = summarize(PLACEHOLDER)
        self.assertEqual(fields["fresh"], "none")
        self.assertEqual(
            fields["ofs"],
            "up to 86,418,887 equity shares of face value ₹1 each, aggregating up to ₹[●] million",
        )
        self.assertEqual(fields["total"], fields["ofs"])
        self.assertNotIn("promoter", fields)
        self.assertIn("South Asian Breweries Pte. Ltd", fields["sellers"])
        self.assertIn("Kotak Mahindra Capital Company Limited", fields["bankers"])
        self.assertIn("J.P. Morgan India Private Limited", fields["bankers"])

    def test_a_broken_not_applicable_stays_in_the_fresh_column(self):
        text = """
        DETAILS OF THE OFFER TO THE PUBLIC
        TYPE FRESH ISSUE OFFER FOR SALE TOTAL OFFER SIZE ELIGIBILITY AND RESERVATION
        Offer for Sale Not applicabl e Up to 997,461,45 6 Equity Shares of face value of ₹10 each aggregating up to ₹[●] million Up to 997,461,456 Equity Shares of face value of ₹10 each aggregating up to ₹[●] million
        The Offer is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "none")
        self.assertIn("997,461,456", fields["ofs"])
        self.assertEqual(fields["total"], fields["ofs"])

    def test_business_description_is_not_cut_off(self):
        paragraph = (
            "We are an alcoholic beverage company that offers a portfolio of quality internationally "
            "recognized beer brands in India. We have approximately two decades of presence in India "
            "and are part of the Carlsberg Group, which has a 178-year legacy in the global alcobev "
            "industry. We are one of India's fastest growing1 alcobev companies by revenue CAGR from "
            "FY2024 to FY2026 (source: CRISIL Report)."
        )
        fields = summarize("Business overview " + paragraph + " b. Industries served and typical customers")
        self.assertEqual(fields["business"], paragraph.replace("growing1", "growing"))
        self.assertNotIn("...", fields["business"])

    def test_company_description_can_start_with_we_own(self):
        text = (
            "Summary of the primary business We own and operate Burma Burma, India's largest specialty "
            "Burmese restaurant chain. As of July 31, 2026, we operate 22 restaurants across nine cities. "
            "a. Business Overview – Products and Services Our offerings include dine-in and delivery."
        )
        fields = summarize(text)
        self.assertTrue(fields["business"].startswith("We own and operate Burma Burma"))
        self.assertIn("22 restaurants", fields["business"])
        self.assertNotIn("offerings include", fields["business"])

    def test_business_comes_from_the_primary_summary_not_a_clipped_later_line(self):
        later = "Business Overview - Products and Services " + ("Digital connectivity services. " * 80)
        text = (
            "Summary of the primary business We are a technology platform, built on proprietary digital "
            "technology and pan-India digital connectivity. Since our inception, we have played a pivotal "
            "role in democratising access to digital connectivity and digital services in India. "
            "In this context: a) Our Company had 12,477 employees. "
            + later
            + "We are engaged in mobile networks."
        )
        fields = summarize(text)
        self.assertTrue(fields["business"].startswith("We are a technology platform"))
        self.assertIn("democratising access", fields["business"])
        self.assertNotIn("employees", fields["business"])
        self.assertNotIn("engaged", fields["business"])

    def test_the_summary_paragraph_stands_without_the_products_subsection(self):
        text = (
            "Summary of the primary business We are a financial technology company focused on digital gifting. "
            "a. Business Overview - Products and services We act as a program manager for prepaid cards and "
            "offer consumer spend management through our SpendPro platform. "
            "b. Industries served and typical customers Banks and merchants."
        )
        fields = summarize(text)
        self.assertEqual(
            fields["business"],
            "We are a financial technology company focused on digital gifting.",
        )

    def test_lettered_overview_heading_is_not_the_description(self):
        text = (
            "Summary of the primary business a. Business overview – products and services "
            "We are an alcoholic beverage company that offers beer brands in India. "
            "b. Industries served and typical customers Restaurants."
        )
        fields = summarize(text)
        self.assertEqual(
            fields["business"],
            "We are an alcoholic beverage company that offers beer brands in India.",
        )
        labelled = (
            "Summary of the primary business a. Business Overview - products or services offered by our Company "
            "We are the largest beverage company operating in India. "
            "b. Industries served Retailers."
        )
        self.assertTrue(summarize(labelled)["business"].startswith("We are the largest beverage company"))
        sourced = (
            "Summary of the primary business a. Business Overview - Products and Services "
            "As per the CRISIL Report, we are a manufacturer of polymer compounds. "
            "b. Industries served Cable makers."
        )
        self.assertTrue(summarize(sourced)["business"].startswith("As per the CRISIL Report"))

    def test_description_can_open_with_the_company_name(self):
        text = (
            "Summary of the primary business GAMP Services Limited is a compliance and validation company "
            "providing validation and qualification solutions to customers in regulated industries. "
            "a. Business overview – products and services We operate on a B2B business model."
        )
        fields = summarize(text)
        self.assertTrue(fields["business"].startswith("GAMP Services Limited is a compliance"))
        self.assertNotIn("B2B", fields["business"])

    def test_an_unlettered_products_heading_ends_the_summary(self):
        text = (
            "Summary of the primary business Our Business Model We are a technology-led manufacturing platform. "
            "Business overview – products and services We operate through two segments. "
            "1. Our Manufacturing Business offers capital goods."
        )
        fields = summarize(text)
        self.assertEqual(fields["business"], "We are a technology-led manufacturing platform.")

    def test_issue_table_is_read_when_the_banner_comes_first(self):
        fields = summarize("IN THE NATURE OF AN ABRIDGED PROSPECTUS " + ("cover " * 40) + COVER)
        self.assertEqual(fields["fresh"], "₹2,500 crore")
        self.assertEqual(fields["ofs"], "none")

    def test_seller_name_drops_a_column_heading_and_a_page_number(self):
        names = _sellers(
            "(IN ₹ PER EQUITY SHARE OF FACE VALUE OF ₹10 EACH) Inamulhaq Shamsulhaq Iraki "
            "Promoter Selling Shareholder Up to 5,00,000 Equity Shares of face value of ₹10 each aggregating up to ₹[●] lakhs "
            "2 Ankit Kumar Promoter Selling Shareholder Up to 1,600 Equity Shares aggregating up to ₹[●] million"
        )
        self.assertEqual(
            names,
            [
                "Inamulhaq Shamsulhaq Iraki (up to 5,00,000 shares)",
                "Ankit Kumar (up to 1,600 shares)",
            ],
        )

    def test_a_placeholder_amount_does_not_become_the_next_seller(self):
        names = _sellers(
            "Arvind Kondangi Lakshmikumar Promoter Selling Shareholder Up to 1,150,000 Equity Shares "
            "aggregating to ₹[●] million Nil "
            "Ankit Kumar Promoter Selling Shareholder Up to 580,000 Equity Shares aggregating to ₹[●] million"
        )
        self.assertEqual(
            names,
            [
                "Arvind Kondangi Lakshmikumar (up to 1,150,000 shares)",
                "Ankit Kumar (up to 580,000 shares)",
            ],
        )

    def test_banker_table_is_used_when_a_later_mention_has_no_firm(self):
        text = (
            "BOOK RUNNING LEAD MANAGER Name Contact E-mail "
            "Beeline Capital Advisors Private Limited E-mail: ipo@beeline.com "
            "in consultation with the Book Running Lead Manager at https://beelinemb.com/ "
            "REGISTRAR TO THE ISSUE"
        )
        self.assertEqual(_bankers(text), ["Beeline Capital Advisors Private Limited"])

    def test_current_bank_name_is_kept_when_the_old_name_is_in_parentheses(self):
        text = (
            "BOOK RUNNING LEAD MANAGERS "
            "IIFL Capital Services Limited (formerly known as IIFL Securities Limited) E-mail: a@b.com "
            "REGISTRAR TO THE ISSUE"
        )
        self.assertEqual(_bankers(text), ["IIFL Capital Services Limited"])

    def test_a_real_number_in_the_description_is_kept(self):
        fields = summarize(
            "Summary of the primary business We sell coal across grades from G3 to G16. "
            "We have 19 Completed Projects, 28 Ongoing Projects and 33 Upcoming Projects. "
            "a. Business overview Products."
        )
        self.assertIn("G3 to G16", fields["business"])
        self.assertIn("28 Ongoing", fields["business"])

    def test_an_all_caps_bank_name_and_a_grouped_seller_row(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGER Name of Book Running Lead Manager Contact Person Email and Telephone "
            "BEELINE CAPITAL ADVISORS PRIVATE LIMITED Nikhil Shah Email: mb@beelinemb.com "
            "REGISTRAR TO THE ISSUE"
        )
        self.assertEqual(banks, ["Beeline Capital Advisors Private Limited"])
        names = _sellers(
            "See Annexure A Other Selling Shareholders Up to 18,98,400 Equity Shares of face value of ₹5 each "
            "aggregating up to ₹[●] lakhs"
        )
        self.assertEqual(names, ["Other shareholders (up to 18,98,400 shares)"])

    def test_a_website_in_the_email_is_not_part_of_the_next_firm(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGERS SBI Capital Markets Limited Tel: +91 22 4006 9807 "
            "E-mail: secl.ipo@sbicaps.com ICICI Securities Limited Tel: +91 22 6807 7100 "
            "E-mail: secl.ipo@icicisecurities.com REGISTRAR TO THE OFFER"
        )
        self.assertEqual(banks, ["SBI Capital Markets Limited", "ICICI Securities Limited"])

    def test_all_caps_bank_acronyms_stay_uppercase(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGERS ICICI SECURITIES LIMITED Tel: +91 22 6807 7100 "
            "E-mail: icici.ipo@icicisecurities.com "
            "IIFL CAPITAL SERVICES LIMITED E-mail: iifl.ipo@iiflcap.com REGISTRAR TO THE OFFER"
        )
        self.assertEqual(banks, ["ICICI Securities Limited", "IIFL Capital Services Limited"])

    def test_numbered_and_footnoted_seller_names_drop_the_marker(self):
        names = _sellers(
            "(1) Mohanbhai Chanabhai Sorathiya Promoter Selling Shareholder Up to 600,000 Equity Shares of face value of ₹10 each aggregating up to ₹[●] million "
            "@ Puneet Agarwal Promoter Selling Shareholder Up to 13,548,300 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million"
        )
        self.assertEqual(
            names,
            [
                "Mohanbhai Chanabhai Sorathiya (up to 600,000 shares)",
                "Puneet Agarwal (up to 13,548,300 shares)",
            ],
        )

    def test_a_former_name_without_known_as_is_not_the_firm(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGER IIFL Capital Services Limited (formerly IIFL Securities Limited) "
            "E-mail: hdfire.ipo@iiflcap.com REGISTRAR TO THE OFFER"
        )
        self.assertEqual(banks, ["IIFL Capital Services Limited"])

    def test_bank_name_drops_the_email_header(self):
        self.assertEqual(_bank_name("AND E- MAIL SBI Capital Markets Limited"), "SBI Capital Markets Limited")
        self.assertEqual(
            _bank_name("Id Smart Horizon Capital Advisors Private Limited"),
            "Smart Horizon Capital Advisors Private Limited",
        )

    def test_message_includes_the_sebi_page(self):
        body = render(
            "DRHP",
            "Acme Limited",
            "19 Nov 2026",
            {"fresh": "₹100 crore", "objects": "Repayment of borrowings"},
            "https://sebi.example/a",
            "",
        )
        self.assertIn("DRHP · Acme Limited", body)
        self.assertIn("https://sebi.example/a", body)
        self.assertNotIn("Objects", body)

    def test_message_includes_the_full_prospectus_link(self):
        body = render(
            "DRHP",
            "Acme Limited",
            "19 Nov 2026",
            {"fresh": "₹100 crore"},
            "https://www.sebi.gov.in/filings/acme.html",
            "https://www.sebi.gov.in/sebi_data/attachdocs/acme.pdf",
        )
        self.assertIn("https://www.sebi.gov.in/sebi_data/attachdocs/acme.pdf", body)
        self.assertNotIn("https://www.sebi.gov.in/filings/acme.html", body)

    def test_bankers_and_sellers_are_separated(self):
        body = render(
            "RHP",
            "Acme Limited",
            "19 Nov 2026",
            {"bankers": "Choice Capital Advisors Private Limited", "sellers": "none"},
            "https://www.sebi.gov.in/filings/acme.html",
            "https://www.sebi.gov.in/sebi_data/attachdocs/acme.pdf",
        )
        self.assertIn("Bankers: Choice Capital Advisors Private Limited\n\nSelling shareholders: none", body)

    def test_selling_shareholders_are_listed_as_points(self):
        body = render(
            "DRHP",
            "Acko Technology & Services Limited",
            "24 Dec 2026",
            {
                "sellers": "Lightspeed Venture Partners Select IV Mauritius (up to 4,336,415 shares); Intact Ventures Inc. (up to 3,750,003 shares)",
            },
            "https://www.sebi.gov.in/filings/acko.html",
            "https://www.sebi.gov.in/sebi_data/attachdocs/acko.pdf",
        )
        self.assertIn(
            "Selling shareholders:\n"
            "• Lightspeed Venture Partners Select IV Mauritius (up to 4,336,415 shares)\n"
            "• Intact Ventures Inc. (up to 3,750,003 shares)",
            body,
        )
        self.assertNotIn("shares); Intact", body)

    def test_nil_between_two_size_cells_is_an_empty_offer_for_sale(self):
        text = """
        DETAILS OF THE ISSUE
        Fresh Issue Up to 2,70,00,000 Equity Shares of face value of ₹ 10/- each aggregating up to ₹ [●] Lakhs
        NIL
        Up to 2,70,00,000 Equity Shares of face value of ₹ 10/- each aggregating up to ₹ [●] Lakhs
        The Issue is being made pursuant to Regulation 6(1)
        """
        fields = summarize(text)
        self.assertIn("2,70,00,000", fields["fresh"])
        self.assertIn("face value ₹10", fields["fresh"])
        self.assertEqual(fields["ofs"], "none")
        self.assertIn("2,70,00,000", fields["total"])
        self.assertEqual(fields["sellers"], "none")

    def test_seller_table_with_a_share_count_and_no_rupee_cell(self):
        names = _sellers(
            "DETAILS OF THE SELLING SHAREHOLDERS "
            "Vandana Rubber and Chemicals Private Limited Promoter Selling Shareholder 13,63,000 26.67 "
            "Anju Khanna Other Selling Shareholder 60,000 83.33 "
            "Radhika Gupta Promoter Selling Shareholder 2,150 1.47"
        )
        self.assertEqual(
            names,
            [
                "Vandana Rubber and Chemicals Private Limited (13,63,000 shares)",
                "Anju Khanna (60,000 shares)",
                "Radhika Gupta (2,150 shares)",
            ],
        )

    def test_an_arrow_checklist_is_not_the_business_description(self):
        text = (
            "Summary of the primary business "
            "➢ Overview of the Business: Monomark Engineering (India) Limited is engaged in the business of "
            "providing operations and maintenance services to industrial clients. "
            "Through our integrated service offerings, we support our clients in reducing downtime. "
            "➢ Description of Industries served and typical customers Our services are deployed across cement. "
            "➢ Segment reporting details For further details, refer Our Business beginning on page 185."
        )
        business = summarize(text)["business"]
        self.assertIn("engaged in the business of providing operations and maintenance", business)
        self.assertIn("reducing downtime", business)
        self.assertNotIn("➢", business)
        self.assertNotIn("page 185", business)
        self.assertNotIn("Industries served", business)

    def test_the_business_chapter_skips_the_forward_looking_disclaimer(self):
        text = (
            "OUR BUSINESS Some of the information in this section contains forward-looking statements. "
            "You should read the risk factors. "
            "OVERVIEW Monomark Engineering (India) Limited is engaged in the business of providing "
            "operations and maintenance services to industrial clients. "
            "Through our integrated service offerings, we support our clients in reducing downtime. "
            "INDUSTRIAL OPERATIONS AND MAINTENANCE Our O&M services involve plant support."
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("Monomark Engineering (India) Limited is engaged"))
        self.assertIn("reducing downtime", business)
        self.assertNotIn("forward-looking", business)
        self.assertNotIn("plant support", business)

    def test_a_product_catalogue_is_not_the_business_description(self):
        text = (
            "Summary of the primary business of Our Company We are engaged in the business of "
            "manufacturing of tyres, tyre-flaps, tubes and rubber compound. "
            "Our tyre portfolio primarily caters to the 2-wheeler and 3-wheeler segments. "
            "Whereas, rubber compound is used in other rubber materials. "
            "We have in total five manufacturing plants. "
            "Manufacturing and Selling: A business model wherein a company sells under its own brand. "
            "Contract Manufacturing: Contract manufacturing is an outsourcing arrangement."
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("We are engaged in the business of manufacturing"))
        self.assertIn("2-wheeler", business)
        self.assertIn("five manufacturing plants", business)
        self.assertNotIn("own brand", business)
        self.assertNotIn("outsourcing", business)

    def test_a_heading_on_its_own_line_ends_the_description(self):
        text = (
            "Summary of the primary business of our Company\n"
            "We are engaged in the business of manufacturing tyres and tubes. "
            "Our portfolio caters to two-wheelers. "
            "We have five manufacturing plants.\n"
            "\n"
            "The Business Overview Including Products Offered by our Company\n"
            "\n"
            "Manufacturing and Selling: A later section about brands.\n"
        )
        business = summarize(text)["business"]
        self.assertIn("manufacturing tyres", business)
        self.assertIn("five manufacturing plants", business)
        self.assertNotIn("later section", business)
        self.assertNotIn("Including Products", business)

    def test_an_overview_heading_introduces_the_description(self):
        text = (
            "OUR BUSINESS Some of the information in this section contains forward-looking statements. "
            "Industry Overview begins on page 190. "
            "Overview We are a global luxury food services business focused on curated culinary experiences. "
            "As per the F&S Report, we were the largest player by revenue in Fiscal 2025.\n"
            "Our Businesses\n"
            "Events Catering We provide catering services.\n"
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("We are a global luxury food services"))
        self.assertIn("Fiscal 2025", business)
        self.assertNotIn("forward-looking", business)
        self.assertNotIn("Events Catering", business)

    def test_a_pointer_to_another_chapter_is_not_kept(self):
        text = (
            "Summary of the primary business "
            "We are a manufacturer of polymer compounds. "
            'For more details, please refer to "Our Business" on page 247.'
        )
        self.assertEqual(
            summarize(text)["business"],
            "We are a manufacturer of polymer compounds.",
        )

    def test_a_total_without_a_rupee_sign_before_the_placeholder_is_kept(self):
        text = (
            "FRESH ISSUE "
            "Up to 15,808,000 Equity Shares of face value of ₹2 each aggregating up to ₹[●] million. "
            "Up to 8,242,000 Equity Shares of face value of ₹2 each aggregating up to ₹[●] million. "
            "Up to 24,050,000 Equity Shares of face value of ₹2 each aggregating up to [●] million. "
            "The Offer is being made pursuant to Regulation 6(1)"
        )
        fields = summarize(text)
        self.assertIn("15,808,000", fields["fresh"])
        self.assertIn("8,242,000", fields["ofs"])
        self.assertIn("24,050,000", fields["total"])

    def test_a_split_aggregating_does_not_drop_the_total(self):
        text = (
            "DETAILS OF THE OFFER TO THE PUBLIC TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE "
            "ELIGIBILITY AND RESERVATION Fresh Issue and Offer for Sale "
            "Up to [●] Equity Shares of face value ₹ 1 each aggregating up to ₹ 2,000.00 million "
            "Up to 26,437,236 Equity Shares of face value ₹ 1 each aggregating up to ₹ [●] million "
            "Up to [●] Equity Shares of face value ₹ 1 each aggregati ng up to ₹ [●] million "
            "The Offer is being made pursuant to Regulation 6(2)"
        )
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹200 crore, face value ₹1")
        self.assertIn("26,437,236", fields["ofs"])
        self.assertIn("[●]", fields["total"])

    def test_a_split_first_cell_does_not_swallow_the_offer_for_sale(self):
        text = (
            "DETAILS OF THE OFFER TO THE PUBLIC TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE "
            "ELIGIBILITY AND RESERVATION Fresh Issue and Offer for Sale "
            "Up to [●] equity shares of face value of ₹5 each aggregatin g up to ₹7,500 million "
            "Up to 37,340,400 Equity Shares of face value of ₹5 each aggregating up to ₹[●] million "
            "Up to [●] Equity Shares of face value of ₹5 each aggregating up to ₹[●] million "
            "The Offer is being made pursuant to Regulation 6(1)"
        )
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹750 crore, face value ₹5")
        self.assertIn("37,340,400", fields["ofs"])
        self.assertIn("[●]", fields["total"])

    def test_a_cover_without_a_total_column_repeats_the_fresh_issue(self):
        text = (
            "DETAILS OF THE ISSUE TO THE PUBLIC TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE ELIGIBILITY "
            "Fresh Issue 6,396,000 Equity Shares of face value of ₹10 each, aggregating up to ₹ [●] million "
            "Not applicable The Issue is being made in terms of Regulation 6(1)"
        )
        fields = summarize(text)
        self.assertIn("6,396,000", fields["fresh"])
        self.assertEqual(fields["ofs"], "none")
        self.assertEqual(fields["total"], fields["fresh"])

    def test_a_cross_reference_is_not_the_issue_table(self):
        text = (
            "For details of the Issue, see Capital Structure beginning on page 96. "
            "FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL ISSUE SIZE ELIGIBILITY "
            "Fresh Issue Up to [●] Equity Shares of face value of ₹10 each aggregating up to ₹5,000.00 million "
            "Not applicable Up to [●] Equity Shares of face value of ₹10 each aggregating up to ₹5,000.00 million "
            "The Issue is being made pursuant to Regulation 6(1)"
        )
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹500 crore, face value ₹10")
        self.assertEqual(fields["ofs"], "none")
        self.assertEqual(fields["total"], "₹500 crore, face value ₹10")

    def test_sellers_can_be_stated_as_shares_or_a_placeholder_count(self):
        names = _sellers(
            "Vijendrakumar Bishamber Gupta Promoter Selling Shareholder Up to 12,000,000 Shares of face value of ₹10/- each aggregating up to ₹ [●] million "
            "Multiples Private Equity Fund III Investor Selling Shareholder [●] equity shares of face value of ₹10 each, aggregating up to ₹1,150.00 million"
        )
        self.assertEqual(
            names,
            [
                "Vijendrakumar Bishamber Gupta (up to 12,000,000 shares)",
                "Multiples Private Equity Fund III (₹115 crore)",
            ],
        )

    def test_a_corporate_seller_drops_the_type_and_the_footnote(self):
        names = _sellers(
            "WACA PER EQUITY SHARE (IN ₹)*^$ Lightspeed Venture Partners Select IV Mauritius Corporate Selling Shareholder "
            "Up to 4,336,415 Equity Shares of face value of ₹ 1 each aggregating to ₹ [●] million"
        )
        self.assertEqual(names, ["Lightspeed Venture Partners Select IV Mauritius (up to 4,336,415 shares)"])

    def test_banker_name_drops_the_previous_sentence(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGER Contact Person Telephone and Email "
            "UPI mandate end time and date shall be at 5:00 p.m. on the Bid/Issue Closing Date. "
            "BEELINE CAPITAL ADVISORS PRIVATE LIMITED Nikhil Shah Email: mb@beelinemb.com "
            "REGISTRAR TO THE ISSUE"
        )
        self.assertEqual(banks, ["Beeline Capital Advisors Private Limited"])
        self.assertEqual(
            _bankers(
                "BOOK RUNNING LEAD MANAGERS J.P. Morgan India Private Limited E-mail: a@b.com REGISTRAR TO THE OFFER"
            ),
            ["J.P. Morgan India Private Limited"],
        )

    def test_business_keeps_the_opening_year_and_rejects_a_page_pointer(self):
        text = (
            "Summary of the primary business a. Business Overview – Products and Services "
            "Incorporated in 2014, we operate on a business-to-business model and export rice. "
            "b. Industries Served Food companies."
        )
        self.assertTrue(summarize(text)["business"].startswith("Incorporated in 2014"))
        pointer = summarize(
            'Summary of the primary business " beginning on page 131 of the Red Herring Prospectus.'
        )
        self.assertNotIn("business", pointer)
        bullet = (
            "We are India's largest direct-to-consumer retail insurer. "
            "Summary of the primary business • embedded distribution channel, integrating insurance into partner platforms. "
            "c. Segment Reporting Our reportable segments."
        )
        self.assertTrue(summarize(bullet)["business"].startswith("We are India's largest"))

    def test_a_chapter_overview_can_open_with_the_year_the_company_began(self):
        text = (
            "OUR BUSINESS\n"
            "Some of the information in this section contains forward-looking statements. "
            "You should read Risk Factors before making an investment.\n"
            "OVERVIEW\n"
            "Established in 2015, we are a non-deposit taking non-banking financial company "
            "registered with the Reserve Bank of India. We primarily provide small business loans.\n"
            "Our strengths"
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("Established in 2015, we are"))
        self.assertIn("small business loans", business)

    def test_a_business_chapter_uses_the_company_sentence_after_the_disclaimer(self):
        text = (
            "OUR BUSINESS\n"
            "An investment in our Equity Shares involves a high degree of risk. "
            "You should carefully consider all the information in this Red Herring Prospectus.\n"
            "We are a diversified medical products and laboratory solutions company. "
            "We operate manufacturing facilities in India and Germany."
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("We are a diversified medical products"))
        self.assertIn("manufacturing facilities", business)
        labeled = summarize(
            "OUR BUSINESS\nAbout our Company We are a diversified medical products company. "
            "We operate manufacturing facilities in India."
        )["business"]
        self.assertTrue(labeled.startswith("We are a diversified medical products"))

    def test_contract_manufacturing_is_kept_when_that_is_the_business(self):
        text = (
            "Summary of the primary business "
            "We are engaged in the business of contract manufacturing of precision parts "
            "for automotive companies. "
            "a. Industries served Vehicle makers."
        )
        business = summarize(text)["business"]
        self.assertIn("contract manufacturing of precision parts", business)
        self.assertNotIn("Vehicle makers", business)

    def test_bankers_keep_360_one_and_bnp_paribas(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGERS "
            "BNP Paribas Ankur Thacker E-mail: a@bnpparibas.com "
            "360 ONE WAM Limited Devesh Patkar E-mail: jio@360.one "
            "REGISTRAR TO THE ISSUE"
        )
        self.assertEqual(banks, ["BNP Paribas", "360 ONE WAM Limited"])

    def test_a_long_banker_table_is_not_cut_at_eight(self):
        rows = " ".join(
            f"Firm {index} Capital Limited Person E-mail: f{index}@bank.com"
            for index in range(1, 10)
        )
        banks = _bankers("BOOK RUNNING LEAD MANAGERS " + rows + " REGISTRAR TO THE ISSUE")
        self.assertEqual(len(banks), 9)

    def test_a_footnote_after_the_seller_name_is_kept(self):
        names = _sellers(
            "DETAILS OF THE OFFER FOR SALE NAME OF THE SELLING SHAREHOLDER "
            "WEIGHTED AVERAGE COST OF ACQUISITION (IN ₹ PER EQUITY SHARE) "
            "Devansh Jain (1) Promoter Selling Shareholder Up to [●] Equity Shares of face value "
            "of ₹1 each aggregating up to ₹ 20,000.00 million 0.70"
        )
        self.assertEqual(names, ["Devansh Jain (₹2,000 crore)"])

    def test_a_split_shareholder_label_still_lists_the_seller(self):
        names = _sellers(
            "DETAILS OF THE SELLING SHAREHOLDERS "
            "Kumaraguru Madurakavi Other Selling Sharehol der "
            "Up to 2,136,000 Equity Shares of face value of ₹2 each aggregating up to ₹[●] million"
        )
        self.assertEqual(names, ["Kumaraguru Madurakavi (up to 2,136,000 shares)"])

    def test_a_bracketed_cost_does_not_become_the_next_seller(self):
        names = _sellers(
            "Paresh Pratap Maniar Promoter Selling Shareholder "
            "Up to 8,93,000 Equity Shares of face value ₹5 each aggregating up to ₹ [●] lakhs. "
            "(11.25) Varun Paresh Maniar Promoter Selling Shareholder "
            "Up to 3,28,000 Equity Shares of face value ₹5 each aggregating up to ₹ [●] lakhs."
        )
        self.assertEqual(
            names,
            [
                "Paresh Pratap Maniar (up to 8,93,000 shares)",
                "Varun Paresh Maniar (up to 3,28,000 shares)",
            ],
        )

    def test_business_label_does_not_eat_the_company_sentence(self):
        text = (
            "1. Summary of the Primary Business "
            "a) Business Overview – Products / Services Offered "
            "NNT Developers Limited is an infrastructure construction and EPC company engaged in civil projects. "
            "The Company operates across the following business verticals."
        )
        business = summarize(text)["business"]
        self.assertTrue(business.startswith("NNT Developers Limited"))

    def test_a_partial_seller_list_says_the_rest_are_in_the_prospectus(self):
        text = (
            "DETAILS OF THE OFFER TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY "
            "Fresh issue of up to [●] equity shares of face value ₹2 each aggregating up to ₹1,200 crore "
            "Offer for sale of up to [●] equity shares of face value ₹2 each aggregating up to ₹2,209.50 crore "
            "Up to ₹3,409.50 crore "
            "The Offer is being made pursuant to Regulation 6(1) "
            "Nikunj Parashar Promoter Selling Shareholder [●] Equity Shares aggregating up to ₹1,500.00 million "
            "For a complete list of the Selling Shareholders, see Annexure A."
        )
        fields = summarize(text)
        self.assertIn("Nikunj Parashar", fields["sellers"])
        self.assertIn("Other selling shareholders: see the prospectus", fields["sellers"])


class CoverVariationTests(unittest.TestCase):
    def test_fresh_only_issue_with_count_footnotes(self):
        for mark, empty in (("*", "Not Applicab\nle"), ("(1)", "Nil")):
            with self.subTest(mark=mark):
                cell = f"Up to 45,75,000{mark} Equity Shares, of face value ₹10 each aggregating up to ₹[●] million"
                fields = summarize(
                    f"DETAILS OF THE ISSUE ELIGIBILITY {cell} {empty} {cell} "
                    "This Issue is being made pursuant to Regulation 6. DETAILS OF THE OFFER FOR SALE Not Applicable"
                )
                self.assertEqual(fields["fresh"], fields["total"])
                self.assertIn("45,75,000 equity shares of face value ₹10", fields["fresh"])
                self.assertEqual((fields["ofs"], fields["sellers"]), ("none", "none"))

    def test_issue_amounts_keep_precision_when_converting_to_crore(self):
        fields = summarize(
            "DETAILS OF THE OFFER ELIGIBILITY Up to ₹8,855 million Up to ₹7,319.85 million "
            "Up to ₹16,174.85 million"
        )
        self.assertEqual((fields["fresh"], fields["ofs"], fields["total"]),
                         ("₹885.50 crore", "₹731.985 crore", "₹1,617.485 crore"))

    def test_incomplete_table_replaced_as_a_unit(self):
        primary = {"fresh": "none", "ofs": "₹300 crore", "sellers": "Bogus (3 shares)",
                   "business": "We operate an air freight forwarding business."}
        full = {"fresh": "₹200 crore", "ofs": "₹100 crore", "total": "₹300 crore", "sellers": "Actual seller"}
        expected = {**full, "business": primary["business"]}
        self.assertEqual(prefer_fields(primary, full), expected)
        self.assertEqual(prefer_fields(full, primary), expected)

    def test_unlabelled_sellers_inside_the_cover_table_only(self):
        heading = "DETAILS OF THE OFFER FOR SALE NAME OF THE SELLING SHAREHOLDER COST PER SHARE (IN ₹)* "
        self.assertEqual(_sellers(
            heading + "Vishal Sanwarprasad Budhia Promoter Up to [●] Equity Shares aggregating up to ₹610 million"
        ), ["Vishal Sanwarprasad Budhia (₹61 crore)"])
        self.assertEqual(_sellers(
            heading + "Rajesh Gupta Up to 900,000 Equity Shares aggregating up to ₹[●] million Nil "
            "Vishal Kejriwal Up to 900,000 Equity Shares aggregating up to ₹[●] million 2.59"
        ), ["Rajesh Gupta (up to 900,000 shares)", "Vishal Kejriwal (up to 900,000 shares)"])
        self.assertEqual(_sellers("Promoters and Selling Shareholders Other Selling Shareholders 3. Retail"), [])
        self.assertEqual(_sellers(
            heading + "Arun Kelkar Promoter Selling Shareholder 1,536,477 0.48 "
            "RISKS IN RELATION TO THE FIRST OFFER Unrelated Other Selling Shareholders 4"
        ), ["Arun Kelkar (1,536,477 shares)"])

    def test_cost_column_and_nil_do_not_corrupt_names(self):
        sellers = summarize(
            "± Ammar Sdn Bhd Investor Selling Shareholder Upto 140,000 Equity Shares "
            "aggregating up 70 to ₹ [●] million Nilesh Doshi Investor Selling Shareholder Upto 80,000 Equity Shares "
            "For a complete list of Investor Selling Shareholders see Annexure A."
        )["sellers"]
        self.assertEqual(sellers, "Ammar Sdn Bhd (up to 140,000 shares); Nilesh Doshi (up to 80,000 shares); "
                         "Other selling shareholders: see the prospectus")

    def test_unfinished_former_name_at_page_break(self):
        self.assertEqual(_sellers(
            "& Opportunity Fund (formerly known as Bharat Value Trust and India "
            "Investor Selling Shareholder Up to 6,515,500 Equity Shares"
        ), ["Opportunity Fund (up to 6,515,500 shares)"])

    def test_successor_bank_and_unlabelled_emails(self):
        banks = _bankers(
            "BOOK RUNNING LEAD MANAGERS NAME AND LOGO TELEPHONE AND E-MAIL "
            "Centrum Broking Limited (as successor to the merchant banking business of Centrum Capital Limited) "
            "Neha +91 22 1234 5678 contact@example.com "
            "100% Book Built Issue BOI MERCHANT BANKERS LIMITED Contact +91 22 1234 5678 other@example.com "
            "NAME OF REGISTRAR MUFG Intime India Private Limited"
        )
        self.assertEqual(banks, ["Centrum Broking Limited", "BOI Merchant Bankers Limited"])

    def test_overview_keeps_real_opening_and_omits_tables(self):
        overview = "The Company produces specialty chemicals and exports its products."
        for label in ("Products offered by the company", "Products and services offer by our Company",
                      "Including Products / Services Offered by the Company"):
            with self.subTest(label=label):
                fields = summarize(
                    f"Summary of the primary business\na. Business overview, {label}\n{overview} "
                    "Details of revenue generated from each segment are provided below. Particulars Fiscal 2025."
                )
                self.assertEqual(fields["business"], overview)

    def test_industry_context_before_business_description(self):
        fields = summarize(
            "See “Our Business” in this offer document. " + "Contents. " * 900 +
            "\nOUR BUSINESS\nOVERVIEW\n" + "The textile industry includes many sectors. " * 12 +
            "Our Company has grown into a vertically integrated textile manufacturer with capabilities in spinning."
        )
        self.assertTrue(fields["business"].startswith("Our Company has grown into"))

    def test_registration_number_is_not_a_sentence(self):
        fields = summarize(
            "Summary of the primary business\nWe are a lender with registration no. N-14.03651 dated June 26, 2025\n"
            "a) Business Overview – Products and Services: We provide secured retail loans against the pledge of gold.\n"
            "b) Industries served: Retail."
        )
        self.assertEqual(fields["business"], "We provide secured retail loans against the pledge of gold.")

    def test_trim_at_a_real_sentence_not_an_abbreviation(self):
        sentence = "We provide engineering and construction services across India."
        fields = summarize(
            "Summary of the primary business " + sentence + "\n\n239\n" +
            "Our clients include companies in major industries i.e. " + "power and gas, " * 130 + "and oil."
        )
        self.assertEqual(fields["business"], sentence)


if __name__ == "__main__":
    unittest.main()
