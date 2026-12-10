"""Generate realistic but fictional demo data for the two demo clients.

- Phone numbers are in the ACMA fictional mobile block 0491 570 xxx (reserved for TV/film,
  never assigned to a real person), stored as +61491570xxx.
- Emails use example.com (reserved, never delivered).
- Suburbs/postcodes are real so the AI's service-area logic can be tested.

    python data/generate_demo_data.py
"""
import csv
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
random.seed(20260924)

FIRST = ["Jack", "Olivia", "Liam", "Charlotte", "Noah", "Amelia", "William", "Isla", "Thomas", "Mia", "James", "Grace",
         "Oliver", "Chloe", "Lachlan", "Ruby", "Cooper", "Zoe", "Harrison", "Sienna", "Ethan", "Emily", "Mason", "Ava",
         "Lucas", "Harper", "Priya", "Arjun", "Wei", "Mei", "Minh", "Linh", "Sofia", "Marco", "Giulia", "Nikos", "Eleni",
         "Ahmed", "Layla", "Joseph", "Maria", "Jose", "Aroha", "Sarah", "David", "Michelle", "Peter", "Karen", "Steve",
         "Jenny", "Craig", "Leanne", "Darren", "Kylie", "Brett", "Nicole", "Shane", "Fatima", "Hamish", "Tegan"]
LAST = ["Smith", "Jones", "Williams", "Brown", "Wilson", "Taylor", "Johnson", "White", "Martin", "Anderson", "Thompson",
        "Nguyen", "Tran", "Le", "Chen", "Wang", "Li", "Zhang", "Patel", "Singh", "Sharma", "Kumar", "Rossi", "Russo",
        "Papadopoulos", "Nikolaidis", "Khoury", "Haddad", "Santos", "Reyes", "O'Brien", "Kelly", "Ryan", "Murphy",
        "Walsh", "McDonald", "Campbell", "Stewart", "Robinson", "Walker", "Harris", "Clarke", "Lewis", "Hall", "Young",
        "King", "Wright", "Scott", "Green", "Baker", "Adams", "Mitchell", "Roberts", "Turner", "Evans", "Collins"]

PERTH = [("Joondalup", "6027"), ("Scarborough", "6019"), ("Fremantle", "6160"), ("Rockingham", "6168"), ("Mandurah", "6210"),
         ("Midland", "6056"), ("Armadale", "6112"), ("Baldivis", "6171"), ("Ellenbrook", "6069"), ("Canning Vale", "6155"),
         ("Morley", "6062"), ("Subiaco", "6008"), ("Cottesloe", "6011"), ("Wanneroo", "6065"), ("Clarkson", "6030"),
         ("Butler", "6036"), ("Atwell", "6164"), ("Byford", "6122"), ("Kalamunda", "6076"), ("Bayswater", "6053"),
         ("Applecross", "6153"), ("Willetton", "6155"), ("Duncraig", "6023"), ("Hillarys", "6025"), ("Dianella", "6059")]
SYDNEY = [("Parramatta", "2150"), ("Chatswood", "2067"), ("Bondi", "2026"), ("Manly", "2095"), ("Castle Hill", "2154"),
          ("Hornsby", "2077"), ("Ryde", "2112"), ("Epping", "2121"), ("Marrickville", "2204"), ("Newtown", "2042"),
          ("Strathfield", "2135"), ("Burwood", "2134"), ("Dee Why", "2099"), ("Mosman", "2088"), ("Randwick", "2031"),
          ("Coogee", "2034"), ("Kellyville", "2155"), ("Baulkham Hills", "2153"), ("Lane Cove", "2066"), ("Leichhardt", "2040"),
          ("Balmain", "2041"), ("Neutral Bay", "2089"), ("Paddington", "2021"), ("Rouse Hill", "2155"), ("Brookvale", "2100")]

SOLAR_JOBS = [
    ("Quoted 6.6kW solar - did not proceed", "quoted_not_won", (7990, 9800)),
    ("Quoted 10kW solar + battery - did not proceed", "quoted_not_won", (17500, 24900)),
    ("Battery enquiry - no quote issued", "enquiry_no_quote", None),
    ("Installed 5kW solar (no battery)", "past_customer", None),
    ("Installed 6.6kW solar (no battery)", "past_customer", None),
    ("Panel clean + system health check", "past_customer", None),
    ("EV charger enquiry - no quote issued", "enquiry_no_quote", None),
    ("Quoted battery add-on - did not proceed", "quoted_not_won", (9900, 14900)),
]
PLUMB_JOBS = [
    ("Hot water repair - electric 250L", "past_customer", None),
    ("Quoted hot water replacement (heat pump) - did not proceed", "quoted_not_won", (3900, 5600)),
    ("Blocked drain - hydro jet + CCTV", "past_customer", None),
    ("Leak detection - bathroom", "past_customer", None),
    ("Gas heater service", "past_customer", None),
    ("Backflow test (annual, due again)", "past_customer", None),
    ("Quoted bathroom reno rough-in - did not proceed", "quoted_not_won", (6800, 11200)),
    ("Toilet cistern repair", "past_customer", None),
]
NOTES = ["", "", "", "Prefers text", "Works FIFO, 2 weeks on / 1 off", "Asked to call after 5pm", "Has a dog, use side gate",
         "Referred by a neighbour", "Owns an investment property too", "Price was the main objection, said \"too dear\""]


def rows_for(slug, suburbs, jobs, phone_start, n=120):
    out, used = [], set()
    for i in range(n):
        f, l = random.choice(FIRST), random.choice(LAST)
        sub, pc = random.choice(suburbs)
        job, status, qrange = random.choice(jobs)
        year = random.choice([2021, 2022, 2023, 2023, 2024, 2024, 2025])
        date = f"{year}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}"
        num = phone_start + i
        phone = f"0491 570 {num:03d}" if i % 3 else f"+61 491 570 {num:03d}"  # mixed formats on purpose
        email = f"{f}.{l}{i}".lower().replace("'", "") + "@example.com"
        out.append({
            "first_name": f, "last_name": l, "phone": phone, "email": email if i % 5 else "", "suburb": sub, "postcode": pc,
            "last_service": job, "last_job_date": date, "quote_value": str(random.randrange(*qrange, 100)) if qrange else "",
            "status": status, "notes": random.choice(NOTES),
        })
    # Deliberately bad rows the upload must catch
    out[5]["notes"] = "DNC - asked not to be contacted"
    out[17]["status"] = "unsubscribed"
    out[23]["phone"], out[23]["email"] = "", ""
    out[41]["phone"], out[41]["email"] = "12345", "not-an-email"
    out.append(dict(out[10]))  # duplicate
    out.append(dict(out[60]))  # duplicate
    return out


def write_csv(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    write_csv(HERE / "dbr_sunpeak_solar.csv", rows_for("sunpeak-solar", PERTH, SOLAR_JOBS, 100))
    write_csv(HERE / "dbr_harbourline_plumbing.csv", rows_for("harbourline-plumbing", SYDNEY, PLUMB_JOBS, 500))

    leads = {
        "sunpeak-solar": [
            {"full_name": "Priya Nair", "phone": "0491 570 313", "email": "priya.nair@example.com", "suburb": "Joondalup", "postcode": "6027",
             "service": "Solar + battery", "timeframe": "ASAP", "property_type": "Owner occupied",
             "message": "Bills are over $600 a quarter. We want solar and a battery before summer.", "source": "Facebook Lead Ad", "source_detail": "Summer battery campaign"},
            {"full_name": "Craig Walsh", "phone": "0491 570 006", "email": "craig.walsh@example.com", "suburb": "Baldivis", "postcode": "6171",
             "service": "Battery only", "timeframe": "Next 3 months", "property_type": "Owner occupied",
             "message": "Have 6.6kW panels from 2019. Want to add a battery.", "source": "Website Form", "source_detail": "Battery landing page"},
            {"full_name": "Mei Chen", "phone": "0491 570 157", "email": "mei.chen@example.com", "suburb": "Geraldton", "postcode": "6530",
             "service": "Solar", "timeframe": "This year", "property_type": "Owner occupied",
             "message": "How much for 10kW?", "source": "Google Ads", "source_detail": "solar perth"},
            {"full_name": "Tegan Roberts", "phone": "0491 570 158", "email": "", "suburb": "Morley", "postcode": "6062",
             "service": "Solar", "timeframe": "Just researching", "property_type": "Renting",
             "message": "Landlord might be open to it?", "source": "Facebook Lead Ad", "source_detail": "Summer battery campaign"},
            {"full_name": "Hamish Kelly", "phone": "0491 570 159", "email": "hamish.kelly@example.com", "suburb": "Subiaco", "postcode": "6008",
             "service": "EV charger", "timeframe": "Next month", "property_type": "Owner occupied",
             "message": "Picking up an EV in 5 weeks. Already have solar.", "source": "Website Form", "source_detail": "EV page"},
        ],
        "harbourline-plumbing": [
            {"full_name": "Sarah Khoury", "phone": "0491 570 737", "email": "sarah.khoury@example.com", "suburb": "Marrickville", "postcode": "2204",
             "service": "Hot water", "timeframe": "Today", "property_type": "Owner",
             "message": "No hot water since this morning, gas unit about 12 years old.", "source": "Google Local Services", "source_detail": "LSA hot water"},
            {"full_name": "Brett Mitchell", "phone": "0491 570 910", "email": "brett.mitchell@example.com", "suburb": "Dee Why", "postcode": "2099",
             "service": "Blocked drain", "timeframe": "This week", "property_type": "Owner",
             "message": "Kitchen sink draining slow, gurgling in the bathroom too.", "source": "Website Form", "source_detail": "Drains page"},
            {"full_name": "Linh Tran", "phone": "0491 570 911", "email": "linh.tran@example.com", "suburb": "Wollongong", "postcode": "2500",
             "service": "Leak", "timeframe": "Soon", "property_type": "Owner",
             "message": "Water bill doubled, think we have a leak.", "source": "Google Ads", "source_detail": "leak detection sydney"},
            {"full_name": "Joseph Haddad", "phone": "0491 570 912", "email": "joseph@example.com", "suburb": "Parramatta", "postcode": "2150",
             "service": "Backflow test", "timeframe": "Next 2 weeks", "property_type": "Property manager (6 properties)",
             "message": "Need annual backflow tests for a few of our managed properties.", "source": "Website Form", "source_detail": "Commercial page"},
        ],
    }
    (HERE / "test_leads.json").write_text(json.dumps(leads, indent=2))
    print("written: dbr_sunpeak_solar.csv, dbr_harbourline_plumbing.csv, test_leads.json")


if __name__ == "__main__":
    main()
