import unittest

from rhpbot.annexure import annexure_sellers
from rhpbot.columns import named_issue
from rhpbot.reconcile import UNCONFIRMED, issue_balance, seller_balance, settle
from rhpbot.register import confirm_bankers, is_registrar, match_banker
from rhpbot.summary import summarize


COVER = """
DETAILS OF THE OFFER TO THE PUBLIC
TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY
Fresh Issue Up to [●] Equity Shares of face value of ₹5 each aggregating up to ₹5,250.00 million
Offer for Sale Up to [●] Equity Shares of face value of ₹5 each aggregating up to ₹2,000.00 million
Up to [●] Equity Shares of face value of ₹5 each aggregating up to ₹7,250.00 million
The Offer is being made pursuant to Regulation 6(2)
"""


class FaceValueTests(unittest.TestCase):
    def test_priced_amount_keeps_the_face_value(self):
        fields = summarize(COVER)
        self.assertEqual(fields["fresh"], "₹525 crore, face value ₹5")
        self.assertEqual(fields["ofs"], "₹200 crore, face value ₹5")
        self.assertEqual(fields["total"], "₹725 crore, face value ₹5")


class ReconcileTests(unittest.TestCase):
    def test_fresh_plus_sale_equals_total(self):
        fields = {
            "fresh": "₹525 crore, face value ₹5",
            "ofs": "₹200 crore, face value ₹5",
            "total": "₹725 crore, face value ₹5",
        }
        self.assertTrue(issue_balance(fields))
        fields["total"] = "₹700 crore, face value ₹5"
        self.assertFalse(issue_balance(fields))

    def test_share_counts_add_up(self):
        fields = {
            "fresh": "up to 10,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million",
            "ofs": "up to 5,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million",
            "total": "up to 15,000 equity shares of face value ₹10 each, aggregating up to ₹[●] million",
        }
        self.assertTrue(issue_balance(fields))

    def test_mixed_units_are_not_forced_to_add(self):
        fields = {
            "fresh": "₹1,250 crore",
            "ofs": "up to 19,000,000 equity shares of face value ₹1 each, aggregating up to ₹[●] million",
            "total": "up to [●] equity shares of face value ₹1 each, aggregating up to ₹[●] million",
        }
        self.assertIsNone(issue_balance(fields))

    def test_seller_amounts_must_match_the_offer_for_sale(self):
        fields = {
            "ofs": "₹0.3 crore",
            "sellers": "Oak Fund (₹0.1 crore); Pine Fund (₹0.2 crore)",
        }
        self.assertTrue(seller_balance(fields))
        fields["sellers"] = "Oak Fund (₹0.1 crore)"
        self.assertFalse(seller_balance(fields))

    def test_a_contradictory_total_is_not_posted(self):
        settled = settle({
            "fresh": "₹100 crore",
            "ofs": "₹50 crore",
            "total": "₹200 crore",
            "bankers": "Axis Capital Limited",
            "sellers": "none",
        })
        self.assertEqual(settled["fresh"], UNCONFIRMED)
        self.assertEqual(settled["total"], UNCONFIRMED)


class ColumnReaderTests(unittest.TestCase):
    def test_sale_only_header_does_not_invent_a_fresh_issue(self):
        fields = named_issue(
            "DETAILS OF THE OFFER TO THE PUBLIC TYPE OFFER FOR SALE SIZE TOTAL OFFER SIZE ELIGIBILITY "
            "Offer for Sale Up to 86,418,887 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million "
            "Up to 86,418,887 Equity Shares of face value of ₹1 each aggregating up to ₹[●] million "
            "The Offer is being made pursuant to Regulation 6(1)"
        )
        self.assertEqual(fields["fresh"], "none")
        self.assertEqual(fields["ofs"], fields["total"])
        self.assertIn("86,418,887", fields["ofs"])

    def test_named_columns_keep_fresh_sale_and_total(self):
        fields = named_issue(COVER)
        self.assertEqual(fields["fresh"], "₹525 crore, face value ₹5")
        self.assertEqual(fields["ofs"], "₹200 crore, face value ₹5")
        self.assertEqual(fields["total"], "₹725 crore, face value ₹5")


class RegisterTests(unittest.TestCase):
    def test_prospectus_names_match_the_sebi_register(self):
        self.assertTrue(match_banker("Axis Capital Limited"))
        self.assertTrue(match_banker("Kotak Mahindra Capital Company Limited"))
        self.assertTrue(match_banker("J.P. Morgan India Private Limited"))
        self.assertTrue(match_banker("ICICI Securities Limited"))
        self.assertFalse(match_banker("Prachee Dhuri"))

    def test_registrar_is_not_kept_as_a_banker(self):
        self.assertTrue(is_registrar("KFin Technologies Limited"))
        self.assertTrue(is_registrar("MUFG Intime India Private Limited"))
        kept = confirm_bankers(
            "Axis Capital Limited, KFin Technologies Limited, Link Intime India Private Limited"
        )
        self.assertEqual(kept, "Axis Capital Limited")

    def test_unknown_contact_name_is_unconfirmed(self):
        self.assertEqual(confirm_bankers("Prachee Dhuri"), UNCONFIRMED)


class AnnexureTests(unittest.TestCase):
    def test_annexure_is_used_only_when_the_share_counts_add_up(self):
        text = """
        ANNEXURE A
        Name of the Selling Shareholder Date of consent letter Maximum number of Offered Shares
        Promoters
        Harshil Mathur November 3, 2026 NA 6,000,000
        Shashank Kumar November 3, 2026 NA 6,000,000
        Investors
        Alkeon Innovation II (BVI), Ltd. June 12, 2026 May 12, 2026 7,000,000
        ANNEXURE B
        """
        ofs = "up to 19,000,000 equity shares of face value ₹2 each, aggregating up to ₹[●] million"
        rows = annexure_sellers(text, ofs)
        self.assertEqual(len(rows), 3)
        self.assertTrue(any(row.startswith("Harshil Mathur") for row in rows))
        self.assertEqual(annexure_sellers(text, "up to 18,000,000 equity shares"), [])

    def test_a_share_table_annexure_survives_a_split_label(self):
        text = """
        ANNEXURE A
        Name of the Selling Shareholders Type Number of Equity Shares Offered
        Rajeev Jain Promoter Selling Shareholder Up to 3,117,820 Equity Shares of face value of ₹5 each
        Sanskriti Jain Promoter Group Selling Up to 997,266 Equity Shares of face value of ₹5 each
        Divya Jain Promoter Group Selling Shareholder Up to 574,000 Equity Shares of face value of ₹5 each
        """
        rows = annexure_sellers(text, "up to 4,689,086 equity shares")
        self.assertEqual(
            rows,
            [
                "Rajeev Jain (up to 3,117,820 shares)",
                "Sanskriti Jain (up to 997,266 shares)",
                "Divya Jain (up to 574,000 shares)",
            ],
        )


class OlderCoverTests(unittest.TestCase):
    def test_backtick_rupee_and_a_fresh_only_cover_are_read(self):
        text = """
        DETAILS OF OFFER
        Type Fresh Issue Total Offer size Eligibility
        Fresh Issue Fresh Issue of up to 15,840,000 Equity Shares aggregating up to ` [●] million
        Up to 15,840,000 Equity Shares aggregating up to ` [●] million
        RISKS IN RELATION TO THE FIRST OFFER
        The face value of each Equity Share is ` 10.
        """
        fields = summarize(text)
        self.assertIn("15,840,000", fields["fresh"])
        self.assertEqual(fields["ofs"], "none")
        self.assertIn("15,840,000", fields["total"])

    def test_an_older_cover_paragraph_keeps_fresh_sale_and_total_apart(self):
        text = """
        INITIAL PUBLIC OFFER OF UP TO [●] EQUITY SHARES OF FACE VALUE OF ₹ 10 EACH
        AGGREGATING UP TO ₹ 55,500 MILLION COMPRISING A FRESH ISSUANCE OF UP TO [●] EQUITY SHARES
        AGGREGATING UP TO ₹ 3,000 MILLION BY OUR COMPANY (“FRESH ISSUE”) AND AN OFFER FOR SALE OF
        UP TO [●] EQUITY SHARES AGGREGATING UP TO ₹ 52,500 MILLION BY SINGAPORE VII TOPCO III PTE. LTD.
        """
        fields = summarize(text)
        self.assertEqual(fields["fresh"], "₹300 crore, face value ₹10")
        self.assertEqual(fields["ofs"], "₹5,250 crore, face value ₹10")
        self.assertEqual(fields["total"], "₹5,550 crore, face value ₹10")

    def test_a_renamed_or_missing_banker_is_still_posted(self):
        self.assertEqual(
            confirm_bankers("Equirus Capital Private Limited, IIFL Securities Limited, Yogesh Malpani ICICI Securities Limited"),
            "Equirus Capital Private Limited, IIFL Securities Limited, ICICI Securities Limited",
        )


if __name__ == "__main__":
    unittest.main()
