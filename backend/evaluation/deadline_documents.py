"""Made-up documents about deadlines, dates and amounts, written before the repair they test.

REPAIR may be used to find and fix faults. CHECK is run only after the code is
finished, and its results are kept whatever they are. Neither set is the final
score of Phase 3. No real person, place or amount.

deadlines: dates by which somebody must act. other_dates: dates that are not deadlines.
Each deadline has the date Nexus should store, or None when the owner must choose.
"""

REPAIR = {
    "Gym membership": {
        "pages": [
            "Iron Oak Gym membership agreement. The member is Kabir Anand. The membership starts on 10 January 2027 and the first twelve months cost ₹14,400. A joining fee of ₹750 is paid once. A lost card costs ₹120 to replace.",
            "The gym opened in 2011 and was repainted in August 2025. The pool is 25 metres long. Towels are not provided. Lockers are emptied every night, and anything left inside is kept at the desk for two weeks.",
            "The membership renews by itself for another year. To stop this, the member must write to the gym no later than 10 November 2027. A member who moves away may leave early for a fee of ₹1,800. The health form must be handed in by 24 January 2027.",
        ],
        "deadlines": {"10 November 2027": "2027-11-10", "24 January 2027": "2027-01-24"},
        "other_dates": ["10 January 2027", "August 2025"],
        "amounts": ["14,400", "750", "120", "1,800"],
    },
    "Scholarship letter": {
        "pages": [
            "Dear Leela Thomas, we are pleased to offer you the Bright Harbour scholarship for the course that begins on 2 August 2027. The scholarship pays Rs. 60,000 a year for tuition and Rs. 8,500 for books. It was first given in 1994 and has helped 312 students.",
            "Please accept the offer in writing by 15 June 2027. If we do not hear from you, the place goes to another student. Your mark sheets are due on 30 June 2027. The welcome dinner is on 6 August 2027 and costs Rs. 400 for each guest. Questions go to Nina Dsouza in the awards office.",
        ],
        "deadlines": {"15 June 2027": "2027-06-15", "30 June 2027": "2027-06-30"},
        "other_dates": ["2 August 2027", "6 August 2027"],
        "amounts": ["60,000", "8,500", "400"],
    },
    "Repair estimate": {
        "pages": [
            "Estimate from Blue Lantern Plumbing for Omar Sheikh, written on 3 March 2027. New pipes cost 6,200 rupees. Labour costs 4,500 rupees. Taking away the old tank costs 900 rupees. The total is 11,600 rupees. Two people will need three days. This price is valid until 02/04/2027. Half of the total must be paid before work starts. The work has a guarantee of eighteen months.",
        ],
        "deadlines": {"02/04/2027": None},
        "other_dates": ["3 March 2027"],
        "amounts": ["6,200", "4,500", "900", "11,600"],
    },
    "विद्यालय सूचना": {
        "pages": [
            "आनंद विद्यालय की सूचना। नया सत्र 5 अप्रैल 2027 से शुरू होगा। वार्षिक शुल्क ₹12,000 है। बस का शुल्क ₹900 प्रति माह है।\n\nप्रवेश फॉर्म 20 मार्च 2027 तक जमा करना है। वार्षिक खेल दिवस 14 नवंबर 2027 को होगा। प्रधानाचार्य का नाम राकेश जोशी है।",
        ],
        "deadlines": {"20 मार्च 2027": "2027-03-20"},
        "other_dates": ["5 अप्रैल 2027", "14 नवंबर 2027"],
        "amounts": ["12,000", "900"],
    },
}

CHECK = {
    "Conference notice": {
        "pages": [
            "The Green Rivers conference takes place in Silver Hall from 9 September 2027. It is the sixth conference in the series, and the last one was held in October 2024. About 260 people are expected. Entry costs ₹2,750 and students pay ₹1,100. Lunch is included.",
            "Speakers send a summary of their talk by 1 May 2027. The full paper has to reach the editor, Ines Pinto, before 12 July 2027. Rooms at the Lake Hotel cost ₹3,300 a night and must be booked by 20 August 2027. Posters are printed by the conference at a price of ₹650 each. Registration closes on 31 August 2027.",
        ],
        "deadlines": {"1 May 2027": "2027-05-01", "12 July 2027": "2027-07-12", "20 August 2027": "2027-08-20", "31 August 2027": "2027-08-31"},
        "other_dates": ["9 September 2027", "October 2024"],
        "amounts": ["2,750", "1,100", "3,300", "650"],
    },
    "Phone insurance": {
        "pages": [
            "Insurance for one telephone, number N-204, owned by Maya Fernandes. Cover began on 18 February 2027 and ends on 17 February 2028. The monthly price is ₹249. The most that can be paid for one claim is ₹32,000, and the first ₹1,500 of each claim is paid by the owner.",
            "Water damage and theft are covered. A phone that is only lost is not covered. Theft must be reported to the police. Claims are sent with the bill and a photograph. The company answers within five working days. The cover was designed in 2019 together with the Open Phone Club.",
            "To keep the cover, the owner must pay the renewal price of ₹2,690 on or before 3 February 2028. The proof of purchase must be uploaded by 04/03/2027.",
        ],
        "deadlines": {"3 February 2028": "2028-02-03", "04/03/2027": None},
        "other_dates": ["18 February 2027", "17 February 2028"],
        "amounts": ["249", "32,000", "1,500", "2,690"],
    },
    "Garden club minutes": {
        "pages": [
            "Minutes of the Fern Street Garden Club, 7 May 2027. Present: Dev Malik, Rosa Lima and nine members. The club has Rs. 18,250 in the bank. Seeds cost Rs. 2,340 this spring. The greenhouse was built in June 2016 and its door is broken. A new door will cost about Rs. 5,700.",
            "Rosa Lima will ask three carpenters for prices. Members agreed that the plant sale on 19 June 2027 will be held in the yard. Dev Malik must send the insurance papers to the council by 28 May 2027. The next meeting is on 4 June 2027. Nobody objected to the minutes of the last meeting.",
        ],
        "deadlines": {"28 May 2027": "2027-05-28"},
        "other_dates": ["7 May 2027", "June 2016", "19 June 2027", "4 June 2027"],
        "amounts": ["18,250", "2,340", "5,700"],
    },
    "पानी का बिल": {
        "pages": [
            "जल विभाग का बिल। ग्राहक का नाम फ़रहा नक़वी है। यह बिल 2 जून 2027 को बनाया गया। इस महीने का शुल्क 640 रुपये है। पुराना बकाया 210 रुपये है। कुल राशि 850 रुपये है।\n\nबिल का भुगतान 18 जून 2027 तक करें। देर से भुगतान करने पर 50 रुपये का जुर्माना लगेगा। मीटर की अगली जाँच 7 जुलाई 2027 को होगी।",
        ],
        "deadlines": {"18 जून 2027": "2027-06-18"},
        "other_dates": ["2 जून 2027", "7 जुलाई 2027"],
        "amounts": ["640", "210", "850", "50"],
    },
}
