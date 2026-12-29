import unittest

from rhpbot.summary import _bankers, _issue


class OfferTableTests(unittest.TestCase):
    def test_two_column_sale_is_not_new_capital(self):
        for cell in ("₹12,500 million", "18,795,510 Equity Shares of face value ₹1 each aggregating up to ₹[●] million"):
            fields = _issue("DETAILS OF OFFER TO PUBLIC Type Offer for Sale size Total Offer size "
                            f"Eligibility and Reservations Offer for Sale {cell} {cell}")
            self.assertEqual(fields["fresh"], "none")
            self.assertEqual(fields["ofs"], fields["total"])
            self.assertTrue(fields["ofs"].startswith(("₹1,250 crore", "up to 18,795,510")))

    def test_cover_before_reordered_summary(self):
        self.assertEqual(_issue(
            "DETAILS OF OFFER Typer of Offer Fresh Issue Size## Offer for Sale Size Total Offer Size Eligibility "
            "Fresh Issue and Offer for Sale ₹9,000 million ₹2,500 million ₹11,500 million "
            "The Offer is being made pursuant to Regulation 6(1). "
            "Details of the Offer size: Offer ₹11,500 million of which ₹9,000 million and ₹2,500 million"
        ), {"fresh": "₹900 crore", "ofs": "₹250 crore", "total": "₹1,150 crore"})

    def test_later_eligibility_reference_does_not_hide_a_misspelled_table(self):
        fields = _issue(
            "DETAILS OF THE OFFER TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBLITY "
            "Fresh Issue and Offer for Sale [●] Equity Share of face value of ₹2 each aggregating up to ₹7,500 million "
            "5,710,000 Equity Share of face value of ₹2 each aggregating up to ₹[●] million "
            "[ ●] Equity Shares having face value ₹2 aggregating up ₹[●] million "
            "The Offer is being made pursuant to Regulation 6(1). See Eligibility for the Offer."
        )
        self.assertEqual(fields["fresh"], "₹750 crore, face value ₹2")
        self.assertIn("5,710,000 equity shares of face value ₹2", fields["ofs"])
        self.assertIn("[●] equity shares of face value ₹2", fields["total"])

    def test_single_leg_and_unpriced_total(self):
        for absent in ("N.A.", "NIL"):
            fields = _issue(f"DETAILS OF THE ISSUE Type Fresh Issue Offer for Sale Total Issue Size Eligibility "
                            f"100 Equity Shares aggregating up to ₹[●] million {absent} ₹[●] million")
            self.assertEqual(fields["ofs"], "none")
            self.assertIn("100 equity shares", fields["total"])

    def test_bare_total_requires_a_matching_narrative_count(self):
        table = (
            "DETAILS OF THE OFFER TO PUBLIC TYPE FRESH ISSUE OFFER FOR SALE TOTAL OFFER SIZE ELIGIBILTY "
            "1,78,58,740 Equity Shares of face value of ₹10 each aggregating up to ₹[●] lakhs "
            "43,02,656 Equity Shares of face value of ₹10 each aggregating up to ₹[●] lakhs ₹[●] lakhs "
            "The Offer is made pursuant to Regulation 6(1). Initial public offering of "
        )
        self.assertIn("2,21,61,396 equity shares", _issue(table + "2,21,61,396* equity shares")["total"])
        self.assertEqual(_issue(table + "2,21,61,390 equity shares")["total"], "up to ₹[●] lakhs")

    def test_fresh_only_and_sale_only_cover_variants(self):
        fresh = _issue(
            "DETAILS OF THE PUBLIC ISSUE TYPE FRESH ISSUE SIZE TOTAL ISSUE SIZE ELIGIBILITY "
            "Fresh Issue 1,00,00,000 Equity Shares of ₹ 10/- each aggregating up to ₹ [●] lakhs. ₹ [●] lakhs "
            "This Issue is being made pursuant to Regulation 6(1). DETAILS OF OFFER FOR SALE: NOT APPLICABLE"
        )
        self.assertEqual(fresh["ofs"], "none")
        self.assertIn("1,00,00,000", fresh["total"])
        sale = _issue(
            "DETAILS OF THE OFFER Type of Offer Offer for Sale Size Total Offer size Eligibility "
            "Offer for Sale Up to 19,634,960 Equity Shares of face value of ₹ 2 each aggregating up to ₹ [●] million [●]"
        )
        self.assertEqual(sale["fresh"], "none")
        self.assertIn("19,634,960", sale["ofs"])
        self.assertEqual(sale["ofs"], sale["total"])
        mixed = _issue(
            "DETAILS OF OFFER TO PUBLIC AND SELLING SHAREHOLDERS TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY "
            "Fresh issue of up to [●] Equity Shares aggregating up to ₹ 4,900.00 million "
            "Offer for sale of up to 6,551,690 Equity Shares aggregating up to ₹ [●] million "
            "Initial public offer of up to [●] equity shares of face value of ₹ 10 each aggregating up to ₹ [●] million"
        )
        self.assertEqual(mixed["fresh"], "₹490 crore, face value ₹10")
        self.assertIn("6,551,690", mixed["ofs"])
        self.assertIn("[●]", mixed["total"])

    def test_brlm_and_registrar_in_same_header(self):
        self.assertEqual(_bankers(
            "BOOK RUNNING LEAD MANAGER (BRLM) REGISTRAR TO THE OFFER Logo of the BRLM "
            "Fedex Securities Private Limited Email: ipo@fedex.example "
            "Record Services Limited Email: ipo@record.example BID/OFFER PROGRAMME"
        ), ["Fedex Securities Private Limited"])
