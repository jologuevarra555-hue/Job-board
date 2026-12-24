"""Pay that a posting only names in its text (pipeline/pay.py). The wordings are real ones from employers on the board."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline.board import build_board
from pipeline.pay import pay, shown

ROOT = Path(__file__).resolve().parent.parent


class Pay(unittest.TestCase):
    def check(self, cases):
        for text, expected in cases.items():
            self.assertEqual(pay(text), expected, text)

    def test_ways_employers_write_pay(self):
        self.check({
            "Salary range: $70,000 – $75,000": "$70,000 to $75,000 a year",
            "Rate of Pay: $25.51Min (as per collective agreement)": "$25.51 an hour",
            "The hiring range for this position is $80 000–102 000 per year.": "$80,000 to $102,000 a year",
            "The current range is $ 70 000 and $135 000. This role is": "$70,000 to $135,000 a year",
            "Salary Range:\n$88 240,00 - $132 360,00\n": "$88,240 to $132,360 a year",
            "The expected base pay range is $80.000,00- $85.000,00 .This": "$80,000 to $85,000 a year",
            "Salary: 92,795$ to 121,795$": "$92,795 to $121,795 a year",
            "Salary: $63.000.\nSalary Range": "$63,000 a year",
            "Salary Information: $35.548 - $47.634 per hour (2024 rates of pay)": "$35.55 to $47.63 an hour",
            "Pay Range - $59-$75K CAD": "$59,000 to $75,000 a year",
            "Pays 40$/h to 45$/h, depending on experience": "$40.00 to $45.00 an hour",
            "Why join our team?\n$24.21\\hour, paid weekly": "$24.21 an hour",
            "Pay Band 6: $3,066.00 to $4,079.00 bi-weekly": "$3,066 to $4,079 every two weeks",
            "The current salary range is $4,068.08 to $5,127.00 per month.": "$4,068.08 to $5,127 a month",
            "Competitive salaries (up to CA$250,000) that lead the market": "Up to $250,000 a year",
        })

    def test_the_whole_range_is_shown(self):
        self.check({
            "salary range is $119,768 (minimum) - $159,433 (midpoint) - $199,099 (maximum).": "$119,768 to $199,099 a year",
            "USW Pay Band 11 -- $79,640 with an annual step progression to a maximum of $101,845.": "$79,640 to $101,845 a year",
            "Pay Range Minimum:\n$89,420.99\nPay Range Maximum:\n$134,130.81\nPosting": "$89,420.99 to $134,130.81 a year",
            "Hourly rate\nGrade: 4\nMin: $23.43\nMid: $26.72\nMax: $29.48": "$23.43 to $29.48 an hour",
            "Salary: $20.852, $21.449, $22.062, $22.692, $23.342\nGrow": "$20.85 to $23.34 an hour",
            "Annual Pay Range: \nStep 1: $104,156 to Step 10: $148,824": "$104,156 to $148,824 a year",
        })

    def test_the_best_of_several_amounts(self):
        self.check({
            "Salary Range:\n$60,900—$79,450 CAD\nOTE (On-Target-Earnings) Range:\n$87,000—$113,500 CAD": "$60,900 to $79,450 a year",
            "Salary\n$5,896.65 - $7,749.28 bi-weekly ($153,902.57 - $202,256.21 annually)": "$153,902.57 to $202,256.21 a year",
            "US pay range $120,000 - $150,000 USD\nCanada pay range $110,000 - $140,000 CAD": "$110,000 to $140,000 a year",
            "Pay\nUnited States (figures in USD)\n$191,700 - $230,000\nCanada (figures in CAD)\n$150,000 - $180,000": "$150,000 to $180,000 a year",
            "Pay Details:\n$24.25 - $32.50 USD": "$24.25 to $32.50 an hour (US dollars)",
        })

    def test_amounts_that_are_not_the_pay(self):
        for text in ("Signing bonus of $30,000", "Pay rate - $0.56/mile", "You manage budgets of $50,000 to $100,000", "Evening shift premium of $25 per hour",
                     "Rate of Pay: $153.75 per day + Food", "Annual spending account of $30,000 to $40,000", "Pay Rate: $70-$100/visit",
                     "Our funds raised $45,000 to $60,000 a year", "Salary range is $92,3000- $151,400 CAD.", "Salary: $1,200", "Salary Range:\n$0.00 - $0.00",
                     "Compensation: competitive", ""):
            self.assertEqual(pay(text), "", text)

    def test_words_around_the_amount_do_not_hide_it(self):
        self.check({
            "Pay & Benefits\n$64.69": "$64.69 an hour",
            "Sales Associate wage: $18.50": "$18.50 an hour",
            "Annual base salary from $105,000 to $170,000\nAnnual bonus program": "$105,000 to $170,000 a year",
            "Salary range (plus eligibility to receive an incentive) :\n$107,780 - $145,820": "$107,780 to $145,820 a year",
            "Salary: $24.25\nAnnual bonus of 5%": "$24.25 an hour",
            "Salary: $60,000 plus bonus": "$60,000 a year",
        })

    def test_pay_a_hiring_system_gives_without_a_dollar_sign(self):
        for saved, expected in {"CAD 80000 to 95000 per year": "$80,000 to $95,000 per year", "80,000-95,000": "$80,000 to $95,000", "22.50": "$22.50",
                                "55,000 - 60,000 CAD Annually": "$55,000 to $60,000 per year",
                                "24-28 CAD/hr": "$24.00 to $28.00 per hour", "39.03 to 48.78 per hour": "$39.03 to $48.78 per hour",
                                "Subject to Qualifications": "", "Up to 200 days in a 12-month period": "", "Band 9": ""}.items():
            self.assertEqual(shown(saved), expected, saved)


class OnTheBoard(unittest.TestCase):
    def salary(self, **fields):
        job = {"job_key": "https://a/1", "source_id": "edmonton", "title": "Library Clerk", "company": "City", "location": "Edmonton, AB",
               "listed_now": True, "posting_url": "https://jobs.alberta.ca/1", "first_seen": "2026-12-10T00:00:00+00:00", **fields}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "jobs.json"
            file.write_text(json.dumps({"jobs": [job]}))
            return build_board(ROOT, date(2026, 12, 14), file)["jobs"][0]["salary"]

    def test_pay_from_the_text_fills_an_empty_field_only(self):
        text = "You will help our visitors find the books that they are looking for.\nSalary: $25.50 per hour"
        self.assertEqual(self.salary(description=text), "$25.50 an hour")
        self.assertEqual(self.salary(description=text, salary_text="$26.10 to $29.00 per hour"), "$26.10 to $29.00 per hour")
        self.assertEqual(self.salary(description=text, salary_text="Subject to Qualifications"), "$25.50 an hour")
        self.assertEqual(self.salary(description="You will help our visitors.", salary_text="Subject to Qualifications"), "Subject to Qualifications")


if __name__ == "__main__":
    unittest.main()
