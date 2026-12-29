import unittest

from rhpbot.summary import _bankers, _partial_sellers, _sellers, summarize


class CoverNamesTests(unittest.TestCase):
    def test_parallel_headings_leave_out_last_registrar(self):
        self.assertEqual(_bankers(
            "BOOK RUNNING LEAD MANAGERS REGISTRAR TO THE OFFER "
            "Oak Capital Limited Email: ipo@oak.example "
            "Pine Advisors Limited Email: ipo@pine.example "
            "Record Services Limited Email: ipo@record.example "
            "BID/OFFER PROGRAMME Issuer Limited"
        ), ["Oak Capital Limited", "Pine Advisors Limited"])

    def test_brlm_header_noise_and_misspelt_registrar(self):
        self.assertEqual(_bankers(
            "DETAILS OF THE BRLMs CONTACT DETAILS SMC CAPITALS LIMITED Email: ipo@smc.example "
            "U12345MH2020PLC123456 Oak Capital Limited Email: ipo@oak.example "
            "(Please scan this QR Code to view the RHP) Pine Advisors Limited Email: ipo@pine.example "
            "RGISTRAR TO THE ISSUE Record Services Limited"
        ), ["SMC Capitals Limited", "Oak Capital Limited", "Pine Advisors Limited"])

    def test_logo_requires_matching_printed_name(self):
        text = ("BOOK RUNNING LEAD MANAGER Name and logo Contact Person Email: ipo@oakcapital.example "
                "REGISTRAR TO THE ISSUE Record Services Limited ")
        self.assertEqual(_bankers(text), [])
        self.assertEqual(_bankers(text + "Oak Capital Private Limited"), ["Oak Capital Private Limited"])

    def test_costs_and_footnotes_are_not_names(self):
        self.assertEqual(_sellers(
            "NAME OF SELLING SHAREHOLDERS WACA (₹) Oak (India) Ltd**@ Investors Selling Shareholder "
            "Up to 35,000** Equity Shares aggregating up to ₹[●] million 173 "
            "Amit Rao [●] Promoter Shareholder Selling Up to 20,000 of face value of ₹1 each "
            "aggregating up to ₹[●] million [●] "
            "360 ONE Trust Investor Selling Shareholder Up to 15,000 Equity Shares "
            "RISKS IN RELATION TO THE FIRST OFFER Date of Consent 1. Amit Rao Selling Shareholder "
            "Up to 20,000 Equity Shares"
        ), ["Oak (India) Ltd (up to 35,000 shares)", "Amit Rao (up to 20,000 shares)",
            "360 ONE Trust (up to 15,000 shares)"])

    def test_count_only_cover_table(self):
        self.assertEqual(_sellers(
            "DETAILS OF THE OFFER FOR SALE WACA (IN ₹) "
            "Amit Rao Selling Shareholder 20,000 3.50 "
            "Anita Jain Promoter Selling Shareholder Up to 10,000 4.50"
        ), ["Amit Rao (20,000 shares)", "Anita Jain (up to 10,000 shares)"])

    def test_amounts_without_counts_and_abbreviated_types(self):
        self.assertEqual(_sellers(
            "WACA (IN ₹) Oak Fund ISS Up to 4,000 Equity Shares 1.20 "
            "Amit Rao Promoter Selling Shareholder Equity Shares of face value of ₹1 each "
            "aggregating up ₹ 175 million Negligible& ISS: Investor Selling Shareholder"
        ), ["Oak Fund (up to 4,000 shares)", "Amit Rao (₹17.5 crore)"])

    def test_separate_amount_and_unlabelled_rows(self):
        self.assertEqual(_sellers(
            "AGGREGATE AMOUNT OF OFFER FOR SALE (IN ₹ MILLION) WACA (IN ₹) "
            "Oak Ltd Selling Shareholder Up to [●] Equity Shares of face value of ₹1 each Up to 500.00 10.20 0.51"
        ), ["Oak Ltd (₹50 crore)"])
        self.assertEqual(_sellers(
            "DETAILS OF THE OFFER FOR SALE WACA (IN ₹) ON A FULLY DILUTED BASIS* "
            "Amit Rao Promoter Up to [●] Equity Shares aggregating up to ₹12.50 million Nil "
            "Anita Jain Promoter Up to [●] Equity Shares aggregating up to ₹2 million 0.20"
        ), ["Amit Rao (₹1.25 crore)", "Anita Jain (₹0.2 crore)"])

    def test_short_seller_codes_and_contact_names(self):
        self.assertEqual(_sellers(
            "DETAILS OF OFFER FOR SALE WACA (IN ₹) "
            "Siddharth Jain P SS Up to 10,437,355 Equity Shares 5.36 "
            "Lata Rungta O SS Up to 190,000 Equity Shares 0.13"
        ), ["Siddharth Jain (up to 10,437,355 shares)", "Lata Rungta (up to 190,000 shares)"])
        self.assertEqual(_bankers(
            "BOOK RUNNING LEAD MANAGERS JM Financial Limited Tel: 1 E-mail: a@jm.example "
            "Contact Person: Prachee Dhuri Axis Capital Limited Tel: 2 E-mail: b@axis.example "
            "REGISTRAR TO THE OFFER Link Intime India Private Limited"
        ), ["JM Financial Limited", "Axis Capital Limited"])

    def test_partial_lists_only_compare_like_units(self):
        sellers = ["Oak Fund (₹0.1 crore)", "Pine Fund (₹0.2 crore)"]
        self.assertFalse(_partial_sellers(sellers, "₹0.3 crore", ""))
        self.assertTrue(_partial_sellers(sellers, "₹0.4 crore", ""))
        self.assertFalse(_partial_sellers(sellers, "up to 50,000 equity shares", ""))
        fields = summarize(
            "DETAILS OF THE OFFER FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY "
            "Not Applicable Up to 50,000 Equity Shares aggregating up to ₹[●] million "
            "Up to 50,000 Equity Shares aggregating up to ₹[●] million "
            "DETAILS OF THE OFFER FOR SALE WACA (IN ₹) "
            "Amit Rao Promoter Selling Shareholder Up to 25,000 Equity Shares"
        )
        self.assertIn("Other selling shareholders: see the prospectus", fields["sellers"])
