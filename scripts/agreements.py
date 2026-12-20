"""Trade and cooperation agreements covering the 11 Southeast Asian economies.

Hand-maintained inventory (data below), compiled 2026-12-20 from the WTO RTA-IS, ADB ARIC,
the ASEAN agreements database and official or press sources linked per row. Writes
data/agreements.json (for the site) and data/agreements.csv + data/agreement_members.csv (downloads).
With --xlsx PATH it also writes the Excel workbook kept in project files.

Edit the rows below when an agreement is signed, enters into force or changes status, then run:
    python scripts/agreements.py
"""
import csv, json, os, sys, datetime

C = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "VNM", "TLS"]
A10 = C[:10]

def mem(spec):
    """spec: dict code->status, or 'ASEAN10:P' style shortcuts"""
    return spec

def asean(status="P", tls="A", **over):
    d = {c: status for c in A10}
    d["TLS"] = tls
    d.update(over)
    return d

# Verification flags
V = "Checked 2026-12-20 (source linked)"
K = "From records; check against WTO RTA-IS / ARIC"

# columns: id, short, name, group, type, partners(non-SEA), members dict, signed, in_force, latest, status,
#          prov (G S I D IP GP CS TSD ES), source, notes, verify
R = []
def add(*a):
    R.append(a)

WTO = "https://rtais.wto.org"
ARIC = "https://aric.adb.org/fta"
ASEC = "https://agreement.asean.org"

# ---------- ASEAN-internal ----------
add("A01", "AFTA-CEPT", "ASEAN Free Trade Area, Common Effective Preferential Tariff Scheme", "ASEAN internal", "FTA (goods)", "",
    asean(tls="", ), "1992-01-28", "1993-01-01", "Superseded by ATIGA (2010)", "Superseded",
    "G", ASEC, "ASEAN-6 from 1993; VNM 1995, LAO/MMR 1997, KHM 1999.", K)
add("A02", "AFAS", "ASEAN Framework Agreement on Services", "ASEAN internal", "Services", "",
    asean(tls=""), "1995-12-15", "1995-12-15", "Ten packages of commitments; superseded by ATISA", "Superseded",
    "S", ASEC, "", K)
add("A03", "ATIGA", "ASEAN Trade in Goods Agreement", "ASEAN internal", "FTA (goods)", "",
    asean(), "2009-02-26", "2010-05-17", "Second Protocol (upgrade) signed 2025-10-26", "In force",
    "G", ASEC, "Intra-ASEAN tariffs ~0 on 98.6% of lines (ASEAN-6) by 2010; CLMV by 2015/18.", K)
add("A04", "ATIGA upgrade", "Second Protocol to Amend ATIGA (upgraded ATIGA)", "ASEAN internal", "FTA upgrade (goods)", "",
    asean("S"), "2025-10-26", "", "Sept 2026 AEM agreed voluntary early application; entry into force brought forward to end-2026", "Signed, ratifying",
    "G D ES", "https://www.thestar.com.my/aseanplus/aseanplus-news/2026/09/20/asean-adopts-voluntary-early-application-of-upgraded-atiga",
    "Adds supply-chain resilience, NTM disciplines, digital trade facilitation, MSMEs, sustainability. Thailand ratified June 2026.", V)
add("A05", "ACIA", "ASEAN Comprehensive Investment Agreement", "ASEAN internal", "Investment", "",
    asean(), "2009-02-26", "2012-03-29", "Several amending protocols; ASEAN Investment Facilitation Framework (2021)", "In force",
    "I", ASEC, "Replaced the 1998 AIA framework and 1987 IGA.", K)
add("A06", "ATISA", "ASEAN Trade in Services Agreement", "ASEAN internal", "Services", "",
    asean(), "2020-10-07", "2021-04-05", "Review groundwork launched at 58th AEM (Sept 2026)", "In force",
    "S", ASEC, "Moves from positive to negative-list scheduling.", K)
add("A07", "ASEAN MNP", "ASEAN Agreement on Movement of Natural Persons", "ASEAN internal", "Services / labour mobility", "",
    asean(), "2012-11-19", "2016-06-14", "", "In force", "S", ASEC, "", K)
add("A08", "ASEAN e-commerce", "ASEAN Agreement on Electronic Commerce", "ASEAN internal", "Digital", "",
    asean(), "2019-01-22", "2021-12-02", "Superseded in scope by DEFA once in force", "In force", "D", ASEC, "", K)
add("A09", "DEFA", "ASEAN Digital Economy Framework Agreement", "ASEAN internal", "Digital", "",
    asean("S", tls="S"), "2026-11-14", "", "Signed by all 11 trade ministers, Manila", "Signed, ratifying",
    "D S", "https://www.nst.com.my/amp/news/nation/2026/11/1577524/asean-nations-sign-digital-economy-framework-agreement-deepen-economic",
    "Cross-border e-commerce, e-payments, data flows, digital ID, cybersecurity, competition, talent. First region-wide DEA; ASEAN study projected doubling of digital economy to USD 2tn by 2030.", V)
add("A10", "AEC Blueprint / Strategic Plan", "ASEAN Economic Community Blueprint 2015, 2025; AEC Strategic Plan 2026-2030", "ASEAN internal", "Policy framework (non-binding)", "",
    asean(tls="P"), "2007-11-20", "2015-12-31", "AEC Strategic Plan 2026-2030 adopted May 2025 with ASEAN Community Vision 2045", "In force",
    "G S I D", "https://asean.org", "Not a treaty: useful as a timing marker for regional integration pushes.", K)
add("A11", "ASEAN Green Economy FA", "ASEAN Green Economy Framework Agreement (proposed)", "ASEAN internal", "Green economy", "",
    asean("N", tls="N"), "", "", "Preparatory work tasked by 58th AEM (Sept 2026)", "Proposed",
    "TSD", "https://www.allenandgledhill.com/sg/publication/articles/34736/", "", V)

# ---------- ASEAN+1 ----------
add("B01", "ACFTA", "ASEAN-China Free Trade Area (Framework 2002; goods 2004, services 2007, investment 2009)", "ASEAN+1", "FTA", "China",
    asean(tls="A"), "2002-11-04", "2005-07-20", "Goods tariff cuts from 2005 (Early Harvest 2004); FTA complete for ASEAN-6 2010, CLMV 2015", "In force",
    "G S I", ARIC, "Event dates: Early Harvest 2004-01-01; TIG 2005-07-20; TIS 2007-07; investment 2010-02; full FTA 2010-01-01.", K)
add("B02", "ACFTA 2.0", "Protocol to upgrade ACFTA", "ASEAN+1", "FTA upgrade", "China",
    asean(tls="A"), "2015-11-22", "2019-10-22", "In force for all parties Oct 2019", "In force",
    "G S I", ARIC, "Tighter rules of origin (PSR), services and investment liberalisation.", K)
add("B03", "ACFTA 3.0", "ACFTA 3.0 Upgrade Protocol", "ASEAN+1", "FTA upgrade", "China",
    asean("S", tls="A"), "2025-10-28", "2026-12-01", "Took effect 1 Dec 2026 (announced at Manila summit, Nov 2026)", "In force",
    "G D ES TSD", "https://humanprogress.org/upgraded-china-southeast-asia-trade-pact-takes-effect/",
    "Nine new chapters: digital economy, green economy, supply-chain connectivity, standards, SPS, customs, competition/consumer, MSMEs. Check which ASEAN members had completed ratification by 1 Dec 2026; matrix shows S until confirmed.", V)
add("B04", "AJCEP", "ASEAN-Japan Comprehensive Economic Partnership", "ASEAN+1", "EPA", "Japan",
    asean(tls="A"), "2008-04-14", "2008-12-01", "First Protocol (services, investment) in force 2020-08-01", "In force",
    "G S I", ARIC, "Staggered entry into force by member 2008-2010 (IDN 2018).", K)
add("B05", "AKFTA", "ASEAN-Korea Free Trade Area", "ASEAN+1", "FTA", "Korea",
    asean(tls="A"), "2005-12-13", "2007-06-01", "Upgrade negotiations launched 2026", "In force; upgrade negotiating",
    "G S I", ARIC, "TIG 2007; TIS 2009; investment 2009.", V)
add("B06", "AIFTA (AITIGA)", "ASEAN-India Trade in Goods Agreement (+ services & investment 2015)", "ASEAN+1", "FTA", "India",
    asean(tls="A"), "2009-08-13", "2010-01-01", "Review negotiations ongoing since 2023; not concluded in 2026", "In force; review ongoing",
    "G S I", "https://asean.org/wp-content/uploads/2026/08/Overview-ASEAN-India-ao-August-2026.pdf", "", V)
add("B07", "AANZFTA", "ASEAN-Australia-New Zealand FTA", "ASEAN+1", "FTA", "Australia; New Zealand",
    asean(tls="A"), "2009-02-27", "2010-01-01", "Second Protocol (upgrade) signed 2023-08-21, in force 2025", "In force",
    "G S I D IP CS TSD", ARIC, "Upgrade adds e-commerce, competition, trade & sustainable development, MSMEs.", K)
add("B08", "AHKFTA", "ASEAN-Hong Kong, China FTA and Investment Agreement", "ASEAN+1", "FTA", "Hong Kong, China",
    asean(tls="A"), "2017-11-12", "2019-06-11", "Fully in force for all parties 2021", "In force", "G S I", ARIC, "", K)
add("B09", "ACAFTA", "ASEAN-Canada Free Trade Agreement", "ASEAN+1", "FTA", "Canada",
    asean("N", tls=""), "", "", "Substantially concluded 15 Nov 2026 (Manila); signing targeted 2027", "Concluded, not signed",
    "G S I D IP GP CS TSD", "https://www.international.gc.ca/news-nouvelles/2026/2026-11-14-acafta-aleac.aspx?lang=eng",
    "25 chapters incl. procurement, e-commerce, IP, trade & sustainable development.", V)
add("B10", "ASEAN-GCC", "ASEAN-Gulf Cooperation Council FTA (proposed)", "ASEAN+1", "FTA", "GCC",
    asean("N", tls=""), "", "", "Feasibility/groundwork stage (2026)", "Proposed", "", "https://www.allenandgledhill.com/sg/publication/articles/34736/", "", V)
add("B11", "ASEAN-EU FTA", "ASEAN-EU region-to-region FTA", "ASEAN+1", "FTA", "EU",
    asean("N", tls=""), "", "", "Launched 2007, paused 2009 in favour of bilateral FTAs; stocktaking only", "Paused",
    "", "https://policy.trade.ec.europa.eu", "ASEAN-EU Comprehensive Air Transport Agreement signed 2022.", K)

# ---------- Mega-regional / plurilateral ----------
add("M01", "RCEP", "Regional Comprehensive Economic Partnership", "Mega-regional", "FTA", "Australia; China; Japan; Korea; New Zealand",
    dict(BRN="P", KHM="P", IDN="P", LAO="P", MYS="P", MMR="R", PHL="P", SGP="P", THA="P", VNM="P", TLS="A"),
    "2020-11-15", "2022-01-01", "Accession working group for Hong Kong, Sri Lanka, Chile, Bangladesh (2026)", "In force",
    "G S I D IP GP CS", "https://rcepsec.org",
    "EIF by member: BRN KHM LAO SGP THA VNM 2022-01-01; MYS 2022-03-18; IDN 2023-01-02; PHL 2023-06-02; MMR ratified 2021 but not applied by others since the coup. First FTA among China, Japan and Korea; cumulation of origin across 15.", K)
add("M02", "CPTPP", "Comprehensive and Progressive Agreement for Trans-Pacific Partnership", "Mega-regional", "FTA (deep)",
    "Australia; Canada; Chile; Japan; Mexico; New Zealand; Peru; UK",
    dict(BRN="P", KHM="", IDN="A", LAO="", MYS="P", MMR="", PHL="A", SGP="P", THA="", VNM="P", TLS=""),
    "2018-03-08", "2018-12-30", "June 2026: Commission began accession talks with Indonesia, Philippines (and UAE); Costa Rica concluded", "In force",
    "G S I D IP GP CS TSD", "https://www.thestar.com.my/aseanplus/aseanplus-news/2026/06/26/philippines-uae-and-indonesia-to-start-cptpp-accession-talks",
    "EIF: SGP 2018-12-30; VNM 2019-01-14; MYS 2022-11-29; BRN 2023-07-12. Thailand has considered applying. SOE, labour, environment chapters: the deepest disciplines any SEA economy has taken on.", V)
add("M03", "TPSEP (P4)", "Trans-Pacific Strategic Economic Partnership", "Mega-regional", "FTA", "Chile; New Zealand",
    dict(BRN="P", SGP="P"), "2005-07-18", "2006-05-28", "Precursor of TPP/CPTPP", "In force",
    "G S GP CS", WTO, "", K)
add("M04", "IPEF", "Indo-Pacific Economic Framework for Prosperity", "Mega-regional", "Economic framework (no tariffs)",
    "US; Japan; Korea; India; Australia; NZ; Fiji",
    dict(BRN="P", IDN="P", MYS="P", PHL="P", SGP="P", THA="P", VNM="P"),
    "2023-11-14", "2024-02-24", "Clean & Fair Economy agreements in force Oct 2024; US engagement uncertain since 2025", "In force (uncertain)",
    "ES TSD", "https://www.commerce.gov/ipef", "Supply Chain Agreement signed Nov 2023 (in force Feb 2024). No market access.", K)
add("M05", "DEPA", "Digital Economy Partnership Agreement", "Plurilateral", "Digital", "Chile; New Zealand; Korea",
    dict(SGP="P"), "2020-06-12", "2021-01-07", "Korea acceded 2024; several applicants", "In force", "D", "https://www.mti.gov.sg", "", K)

# ---------- EU / EFTA / UK ----------
add("E01", "EUSFTA", "EU-Singapore Free Trade Agreement", "EU", "FTA", "EU", dict(SGP="P"),
    "2018-10-19", "2019-11-21", "Investment Protection Agreement (EUSIPA) awaiting ratification by all EU states", "In force",
    "G S D IP GP CS TSD", "https://policy.trade.ec.europa.eu", "", K)
add("E02", "EU-SG DTA", "EU-Singapore Digital Trade Agreement", "EU", "Digital", "EU", dict(SGP="P"),
    "2025-05-07", "2026-02-01", "", "In force", "D",
    "https://policy.trade.ec.europa.eu/news/eu-singapore-digital-trade-agreement-enters-force-2026-02-02_en", "EU's first stand-alone digital trade agreement.", V)
add("E03", "EVFTA", "EU-Vietnam Free Trade Agreement", "EU", "FTA", "EU", dict(VNM="P"),
    "2019-06-30", "2020-08-01", "Investment Protection Agreement (EVIPA) awaiting ratification", "In force",
    "G S D IP GP CS TSD", "https://policy.trade.ec.europa.eu", "Labour and environment (TSD) chapter; Vietnam ratified ILO conventions alongside.", K)
add("E04", "IEU-CEPA", "EU-Indonesia Comprehensive Economic Partnership Agreement", "EU", "CEPA", "EU", dict(IDN="S"),
    "2026-11-21", "", "Concluded Sept 2025; signed Nov 2026; target entry into force 1 Jan 2027", "Signed, ratifying",
    "G S I D IP GP CS TSD", "https://www.eurasiareview.com/20122026-ieu-cepa-opening-indonesias-door-to-the-global-stage-analysis/",
    "Talks began 2016; nickel/export-ban and palm oil (EUDR) were sticking points. Check signing date against EC page.", V)
add("E05", "EU-PH FTA", "EU-Philippines FTA", "EU", "FTA", "EU", dict(PHL="N"),
    "", "", "Relaunched Mar 2024; substantially concluded 22 Sep 2026", "Concluded, not signed",
    "G S I D IP GP CS TSD", "https://www.eunews.it/en/2026/09/22/eu-sets-its-sights-on-the-indo-pacific-reaches-free-trade-deal-with-the-philippines/", "", V)
add("E06", "EU-TH FTA", "EU-Thailand FTA", "EU", "FTA", "EU", dict(THA="N"),
    "", "", "Relaunched Mar 2023; chapters on investment and financial services agreed; market access, IP, digital open", "Negotiating",
    "", "https://agrinfo.eu/book-of-reports/eu-trade-policy-digest-januarymarch-2026/", "", V)
add("E07", "EU-MY FTA", "EU-Malaysia FTA", "EU", "FTA", "EU", dict(MYS="N"),
    "", "", "Relaunched Jan 2025; ongoing", "Negotiating", "", "https://policy.trade.ec.europa.eu", "", V)
add("E08", "EU GSP / EBA", "EU unilateral preferences (GSP, GSP+, Everything But Arms)", "EU", "Unilateral preference", "EU",
    dict(KHM="P", LAO="P", MMR="P", PHL="P", IDN="P", TLS="P"), "", "1971-07-01",
    "Cambodia EBA partially withdrawn Aug 2020; Philippines GSP+; Myanmar EBA under review", "In force",
    "G TSD", "https://policy.trade.ec.europa.eu", "Not an agreement but a structural driver for garments in KHM/MMR; LAO and TLS graduating from LDC status.", K)
add("F01", "EFTA-SG", "EFTA-Singapore FTA", "EFTA", "FTA", "Iceland; Liechtenstein; Norway; Switzerland", dict(SGP="P"),
    "2002-06-26", "2003-01-01", "", "In force", "G S I GP", "https://www.efta.int", "", K)
add("F02", "EFTA-ID CEPA", "EFTA-Indonesia CEPA", "EFTA", "CEPA", "Iceland; Liechtenstein; Norway; Switzerland", dict(IDN="P"),
    "2018-12-16", "2021-11-01", "", "In force", "G S I IP TSD", "https://www.efta.int", "Sustainable palm oil provisions.", K)
add("F03", "EFTA-PH", "EFTA-Philippines FTA", "EFTA", "FTA", "Iceland; Liechtenstein; Norway; Switzerland", dict(PHL="P"),
    "2016-04-28", "2018-06-01", "", "In force", "G S I IP TSD", "https://www.efta.int", "", K)
add("F04", "EFTA-TH", "EFTA-Thailand FTA", "EFTA", "FTA", "Iceland; Liechtenstein; Norway; Switzerland", dict(THA="S"),
    "2025-01-23", "", "Thai parliament ratified 17 Jun 2026; entry into force pending EFTA ratifications", "Signed, ratifying",
    "G S I IP GP TSD", "https://www.usasean.org/article/thailand-ratifies-five-trade-agreements-including-its-first-european-fta", "Thailand's first FTA with European countries.", V)
add("F05", "EFTA-MY EEPA", "EFTA-Malaysia Economic Partnership Agreement", "EFTA", "EPA", "Iceland; Liechtenstein; Norway; Switzerland", dict(MYS="S"),
    "2025-06-23", "", "Ratification pending", "Signed, ratifying", "G S I IP TSD", "https://www.efta.int/media-resources/news/efta-and-malaysia-sign-economic-partnership-agreement-joint-communique", "", V)
add("F06", "EFTA-VN", "EFTA-Vietnam FTA", "EFTA", "FTA", "Iceland; Liechtenstein; Norway; Switzerland", dict(VNM="N"),
    "", "", "Negotiating since 2012", "Negotiating", "", "https://www.efta.int", "", K)
add("U01", "UKSFTA", "UK-Singapore FTA (rollover of EUSFTA)", "UK", "FTA", "UK", dict(SGP="P"),
    "2020-12-10", "2021-01-01", "UK-Singapore Digital Economy Agreement in force 2022-06-14", "In force", "G S D IP GP", "https://www.gov.uk", "", K)
add("U02", "UKVFTA", "UK-Vietnam FTA (rollover of EVFTA)", "UK", "FTA", "UK", dict(VNM="P"),
    "2020-12-29", "2021-05-01", "", "In force", "G S IP GP TSD", "https://www.gov.uk", "UK also linked to BRN, MYS, SGP, VNM via CPTPP since Dec 2024.", K)

# ---------- US ----------
add("S01", "USSFTA", "US-Singapore FTA", "US", "FTA", "US", dict(SGP="P"),
    "2003-05-06", "2004-01-01", "", "In force", "G S I D IP GP CS TSD", "https://ustr.gov", "", K)
add("S02", "US ART Malaysia", "US-Malaysia Agreement on Reciprocal Trade", "US", "Reciprocal trade agreement (executive)", "US", dict(MYS="S"),
    "2025-10-26", "", "19% US tariff; validity contested in Malaysia (Mar 2026); leverage weakened by Feb 2026 US Supreme Court IEEPA ruling", "Signed, contested",
    "G D ES", "https://www.blg.com/en/insights/2026/05/the-new-deal-anatomy-of-the-us-new-reciprocal-trade-agreements-in-southeast-asia",
    "Economic-security clauses: mirror US export controls/sanctions on third countries; critical-minerals MOU.", V)
add("S03", "US ART Cambodia", "US-Cambodia Agreement on Reciprocal Trade", "US", "Reciprocal trade agreement (executive)", "US", dict(KHM="S"),
    "2025-10-26", "", "19% US tariff; Cambodia removes tariffs on all US goods", "Signed",
    "G D ES", "https://www.blg.com/en/insights/2026/05/the-new-deal-anatomy-of-the-us-new-reciprocal-trade-agreements-in-southeast-asia", "", V)
add("S04", "US ART Indonesia", "US-Indonesia Agreement on Reciprocal Trade", "US", "Reciprocal trade agreement (executive)", "US", dict(IDN="S"),
    "", "", "Framework July 2025; final agreement signed early 2026 (check date); ratification faces opposition", "Signed, ratifying",
    "G D ES", "https://www.blg.com/en/insights/2026/05/the-new-deal-anatomy-of-the-us-new-reciprocal-trade-agreements-in-southeast-asia", "19% US tariff.", V)
add("S05", "US-TH framework", "US-Thailand Framework for an Agreement on Reciprocal Trade", "US", "Framework (executive)", "US", dict(THA="N"),
    "2025-10-26", "", "Framework only; 19% US tariff", "Framework", "G D ES",
    "https://www.blg.com/en/insights/2026/05/the-new-deal-anatomy-of-the-us-new-reciprocal-trade-agreements-in-southeast-asia", "", V)
add("S06", "US-VN framework", "US-Vietnam Framework for an Agreement on Reciprocal Trade", "US", "Framework (executive)", "US", dict(VNM="N"),
    "2025-10-26", "", "Framework only; 20% US tariff (40% on transshipment announced Jul 2025)", "Framework", "G D ES",
    "https://www.blg.com/en/insights/2026/05/the-new-deal-anatomy-of-the-us-new-reciprocal-trade-agreements-in-southeast-asia",
    "US-Vietnam Bilateral Trade Agreement (2001) is the earlier structural milestone.", V)
add("S07", "US-VN BTA", "US-Vietnam Bilateral Trade Agreement", "US", "Trade agreement (MFN)", "US", dict(VNM="P"),
    "2000-07-13", "2001-12-10", "", "In force", "G S I IP", "https://ustr.gov", "Opened US market at MFN rates; garment and footwear boom followed.", K)

# ---------- Japan ----------
for i, (cc, nm, s, f) in enumerate([
    ("SGP", "Japan-Singapore EPA (JSEPA)", "2002-01-13", "2002-11-30"),
    ("MYS", "Japan-Malaysia EPA (JMEPA)", "2005-12-13", "2006-07-13"),
    ("THA", "Japan-Thailand EPA (JTEPA)", "2007-04-03", "2007-11-01"),
    ("IDN", "Japan-Indonesia EPA (IJEPA)", "2007-08-20", "2008-07-01"),
    ("BRN", "Brunei-Japan EPA (BJEPA)", "2007-06-18", "2008-07-31"),
    ("PHL", "Japan-Philippines EPA (JPEPA)", "2006-09-09", "2008-12-11"),
    ("VNM", "Japan-Vietnam EPA (JVEPA)", "2008-12-25", "2009-10-01"),
], 1):
    add(f"J{i:02d}", nm.split("(")[1].rstrip(")"), nm, "Japan", "EPA", "Japan", {cc: "P"}, s, f,
        "IJEPA amending protocol signed 2024" if cc == "IDN" else "", "In force", "G S I GP", ARIC, "", K)

# ---------- Korea ----------
for i, (cc, nm, s, f, st, note) in enumerate([
    ("SGP", "Korea-Singapore FTA (KSFTA)", "2005-08-04", "2006-03-02", "In force", "Korea-Singapore Digital Partnership Agreement in force 2023-01-14."),
    ("VNM", "Korea-Vietnam FTA (VKFTA)", "2015-05-05", "2015-12-20", "In force", ""),
    ("IDN", "Korea-Indonesia CEPA (IK-CEPA)", "2020-12-18", "2023-01-01", "In force", ""),
    ("KHM", "Korea-Cambodia FTA (CKFTA)", "2021-10-26", "2022-12-01", "In force", ""),
    ("PHL", "Korea-Philippines FTA (PH-KR FTA)", "2023-09-07", "2024-12-31", "In force", ""),
    ("MYS", "Malaysia-Korea FTA (MKFTA)", "2025-10-31", "", "Signed, ratifying", "Signing date is from records; check MITI."),
], 1):
    add(f"K{i:02d}", nm.split("(")[1].rstrip(")"), nm, "Korea", "FTA", "Korea", {cc: "P" if st == "In force" else "S"}, s, f, "", st,
        "G S I", ARIC, note, K)

# ---------- China ----------
add("C01", "CSFTA", "China-Singapore FTA (upgraded 2018; further upgrade 2023)", "China", "FTA", "China", dict(SGP="P"),
    "2008-10-23", "2009-01-01", "Upgrade protocol in force 2019; further upgrade (negative-list services and investment) signed Dec 2023", "In force",
    "G S I D", ARIC, "", K)
add("C02", "CCFTA", "China-Cambodia FTA", "China", "FTA", "China", dict(KHM="P"),
    "2020-10-12", "2022-01-01", "", "In force", "G S I D", ARIC, "Cambodia's first bilateral FTA.", K)

# ---------- India ----------
add("I01", "India-SG CECA", "India-Singapore Comprehensive Economic Cooperation Agreement", "India", "CECA", "India", dict(SGP="P"),
    "2005-06-29", "2005-08-01", "Second review ongoing", "In force", "G S I", ARIC, "", K)
add("I02", "MICECA", "Malaysia-India Comprehensive Economic Cooperation Agreement", "India", "CECA", "India", dict(MYS="P"),
    "2011-02-18", "2011-07-01", "", "In force", "G S I", ARIC, "", K)

# ---------- Australia / NZ ----------
for i, (cc, nm, s, f, note) in enumerate([
    ("SGP", "Singapore-Australia FTA (SAFTA)", "2003-02-17", "2003-07-28", "Australia-Singapore Digital Economy Agreement in force 2020-12-08."),
    ("THA", "Thailand-Australia FTA (TAFTA)", "2004-07-05", "2005-01-01", ""),
    ("MYS", "Malaysia-Australia FTA (MAFTA)", "2012-05-22", "2013-01-01", ""),
    ("IDN", "Indonesia-Australia CEPA (IA-CEPA)", "2019-03-04", "2020-07-05", "Strong services, investment and skills components."),
], 1):
    add(f"N{i:02d}", nm.split("(")[1].rstrip(")"), nm, "Australia/NZ", "FTA", "Australia", {cc: "P"}, s, f, "", "In force", "G S I", ARIC, note, K)
for i, (cc, nm, s, f) in enumerate([
    ("SGP", "NZ-Singapore CEP (ANZSCEP)", "2000-11-14", "2001-01-01"),
    ("THA", "Thailand-NZ CEP (TNZCEP)", "2005-04-19", "2005-07-01"),
    ("MYS", "Malaysia-NZ FTA (MNZFTA)", "2009-10-26", "2010-08-01"),
], 5):
    add(f"N{i:02d}", nm.split("(")[1].rstrip(")"), nm, "Australia/NZ", "FTA", "New Zealand", {cc: "P"}, s, f, "", "In force", "G S I", ARIC, "", K)

# ---------- Canada ----------
add("D01", "ICA-CEPA", "Indonesia-Canada CEPA", "Canada", "CEPA", "Canada", dict(IDN="S"),
    "2025-09-24", "", "Entry into force pending (check)", "Signed, ratifying", "G S I D IP GP TSD", ARIC,
    "Signing date from records; Canada Gazette July 2026 order may indicate entry into force.", K)

# ---------- Middle East / others (selected) ----------
for i, (cc, nm, partner, s, f, st) in enumerate([
    ("IDN", "Indonesia-UAE CEPA (IUAE-CEPA)", "UAE", "2022-07-01", "2023-09-01", "In force"),
    ("KHM", "Cambodia-UAE CEPA (CAM-UAE CEPA)", "UAE", "2023-06-08", "", "Signed (check EIF)"),
    ("MYS", "Malaysia-UAE CEPA (MY-UAE CEPA)", "UAE", "2025-01-13", "", "Signed (check EIF)"),
    ("VNM", "Vietnam-UAE CEPA (VN-UAE CEPA)", "UAE", "2024-10-28", "", "Signed (check EIF)"),
    ("THA", "Thailand-UAE CEPA (TH-UAE CEPA)", "UAE", "2025-01-14", "", "Signed (check EIF)"),
    ("PHL", "Philippines-UAE CEPA (PH-UAE CEPA)", "UAE", "2025", "", "Signed (check)"),
    ("SGP", "GCC-Singapore FTA (GSFTA)", "GCC", "2008-12-15", "2013-09-01", "In force"),
    ("VNM", "Vietnam-Eurasian Economic Union FTA (VN-EAEU)", "EAEU", "2015-05-29", "2016-10-05", "In force"),
    ("VNM", "Vietnam-Israel FTA (VIFTA)", "Israel", "2023-07-25", "2024-11-17", "In force (check)"),
    ("IDN", "Indonesia-EAEU FTA (I-EAEU)", "EAEU", "2025-12", "", "Signed (check)"),
    ("THA", "Thailand-Sri Lanka FTA (SLTFTA)", "Sri Lanka", "2024-02-03", "", "Signed (check EIF)"),
    ("SGP", "Singapore-Mercosur FTA (MSFTA)", "Mercosur", "2023-12-07", "", "Signed, partial EIF (check)"),
    ("SGP", "Pacific Alliance-Singapore FTA (PASFTA)", "Chile; Colombia; Mexico; Peru", "2022-01-26", "", "Signed (check EIF)"),
], 1):
    st_code = "P" if st.startswith("In force") else "S"
    add(f"O{i:02d}", nm.split("(")[1].rstrip(")"), nm, "Other bilateral", "CEPA/FTA", partner, {cc: st_code}, s, f, "", st, "G S I", ARIC,
        "", K)

# ---------- Non-trade cooperation that bears on structural change ----------
add("X01", "CMIM", "Chiang Mai Initiative Multilateralisation (ASEAN+3)", "Cooperation (financial)", "Financial safety net", "China; Japan; Korea; Hong Kong",
    asean(tls=""), "2009-12-28", "2010-03-24", "USD 240bn; AMRO surveillance; Rapid Financing Facility added 2024-25", "In force",
    "", "https://www.amro-asia.org", "Links to Crises tab and buffers.", K)
add("X02", "JETP Indonesia", "Just Energy Transition Partnership, Indonesia", "Cooperation (energy)", "Climate finance partnership", "IPG (G7+ partners)",
    dict(IDN="P"), "2022-11-15", "2022-11-15", "US withdrew Mar 2025; other partners continue", "Active",
    "TSD", "https://jetp-id.org", "USD 20bn pledged; coal phase-down. Links to External drivers climate block.", K)
add("X03", "JETP Vietnam", "Just Energy Transition Partnership, Vietnam", "Cooperation (energy)", "Climate finance partnership", "IPG (G7+ partners)",
    dict(VNM="P"), "2022-12-14", "2022-12-14", "US withdrew Mar 2025", "Active", "TSD", "https://www.iea.org", "USD 15.5bn pledged.", K)
add("X04", "APG", "ASEAN Power Grid (MoU 2007, enhanced MoU 2025)", "Cooperation (energy)", "Infrastructure cooperation", "",
    asean(tls=""), "2007-08-23", "2007-08-23", "Enhanced MoU signed 2025; LTMS-PIP multilateral power trade since 2022", "Active",
    "", "https://aseanenergy.org", "", K)


# ---------- Corrections and verification (second pass, 2026-12-20) ----------
WTOL = "WTO RTA-IS list of RTAs (rtais.wto.org/UI/PublicAllRTAList.aspx), read 2026-12-20"
def aric(slug): return f"https://aric.adb.org/fta/{slug}"
FIX = {
 # id: dict of field changes; fields: s, f, m, latest, status, src, notes, ver
 "A02": dict(f="1998-08-12", ver="Checked: " + WTOL),
 "A03": dict(ver="Checked: " + WTOL),
 "A06": dict(ver="Checked: " + WTOL),
 "B04": dict(s="2008-03-26", ver="Checked: " + WTOL, notes="WTO lists goods signed 2008-03-26 (signing completed 2008-04-14), services/investment protocol signed 2019-02-27, in force 2020-08-01."),
 "B05": dict(s="2006-08-24", ver="Checked: ARIC", src=aric("asean-korea-comprehensive-economic-cooperation-agreement"),
             notes="Framework 2005; Trade in Goods signed 2006-08-24, in force 2007-06-01; services 2009-05-01; investment 2009-06-01."),
 "B06": dict(ver="Checked: " + WTOL),
 "B07": dict(latest="Second Protocol (upgrade) signed 2023-08-21, in force 2025-04-21", ver="Checked (upgrade EIF): asean.org 2025-04-21"),
 "B08": dict(s="2018-03-28", ver="Checked: " + WTOL, notes="Leaders' signing in Manila 2017-11-12; WTO records 2018-03-28."),
 "M02": dict(ver="Checked: " + WTOL + "; The Star 2026-06-26"),
 "M01": dict(ver="Checked (signing, EIF 2022-01-01): ARIC", src=aric("regional-comprehensive-economic-partnership")),
 "E01": dict(ver="Checked: " + WTOL),
 "E03": dict(ver="Checked: " + WTOL),
 "F02": dict(ver="Checked: " + WTOL),
 "F03": dict(ver="Checked: " + WTOL),
 "F05": dict(ver="Checked: WTO RTA-IS ID card 602; MITI"),
 "U01": dict(ver="Checked: " + WTOL),
 "U02": dict(f="2021-01-01", ver="Checked: " + WTOL, notes="Applied provisionally from 2021-01-01; UK also linked to BRN, MYS, SGP, VNM via CPTPP since Dec 2024."),
 "S01": dict(ver="Checked: ARIC", src=aric("united-states-singapore-free-trade-agreement")),
 "S04": dict(s="2026-02-19", latest="Signed Feb 2026 (day to confirm); ratification faces opposition; US Supreme Court IEEPA ruling followed on 2026-02-20",
             ver="Checked (month): Jakarta Post 2026-02-20, White House fact sheet Feb 2026"),
 "J02": dict(ver="Checked: ARIC", src=aric("japan-malaysia-economic-partnership-agreement")),
 "J03": dict(ver="Checked: ARIC", src=aric("japan-thailand-economic-partnership-agreement")),
 "J04": dict(ver="Checked: ARIC", src=aric("japan-indonesia-economic-partnership-agreement"), latest="Amendment to IJEPA discussed 2023-24"),
 "J06": dict(ver="Checked: ARIC", src=aric("japan-philippines-economic-partnership-agreement")),
 "J07": dict(ver="Checked: ARIC", src=aric("japan-viet-nam-economic-partnership-agreement")),
 "K01": dict(ver="Checked: ARIC", src=aric("korea-singapore-free-trade-agreement")),
 "K02": dict(ver="Checked: " + WTOL),
 "K03": dict(ver="Checked: " + WTOL),
 "K04": dict(ver="Checked: " + WTOL),
 "K06": dict(s="2025-10-27", ver="Checked: MITI joint statement 2025-10-27", notes="Signed on the sidelines of the 47th ASEAN Summit; entry into force pending."),
 "C02": dict(ver="Checked: " + WTOL),
 "I01": dict(ver="Checked: ARIC", src=aric("india-singapore-comprehensive-economic-cooperation-agreement")),
 "I02": dict(ver="Checked: ARIC", src=aric("malaysia-india-comprehensive-economic-cooperation-agreement")),
 "N01": dict(ver="Checked: ARIC", src=aric("singapore-australia-free-trade-agreement"), latest="Upgrade in force 2017-12-01; Digital Economy Agreement in force 2020-12-08"),
 "N02": dict(ver="Checked: ARIC", src=aric("thailand-australia-free-trade-agreement")),
 "N03": dict(ver="Checked: ARIC", src=aric("malaysia-australia-free-trade-agreement")),
 "N04": dict(ver="Checked: " + WTOL),
 "N07": dict(ver="Checked: ARIC", src=aric("malaysia-new-zealand-free-trade-agreement")),
 "D01": dict(f="2026-12-01", m={"IDN": "P"}, status="In force", latest="In force 2026-12-01", ver="Checked: " + WTOL,
             notes="Indonesia's first FTA with a North American country."),
 "O01": dict(ver="Checked: " + WTOL),
 "O02": dict(f="2024-01-31", m={"KHM": "P"}, status="In force", ver="Checked: ATB Legal UAE CEPA overview (2026)"),
 "O03": dict(s="2025-01-14", f="2025-10-01", m={"MYS": "P"}, status="In force", ver="Checked: ATB Legal UAE CEPA overview (2026)"),
 "O04": dict(f="2026-02-03", m={"VNM": "P"}, status="In force", ver="Checked (EIF): Middle East Briefing; signing date from records"),
 "O05": dict(s="", m={"THA": "N"}, status="Concluded, not signed", latest="Negotiations concluded 2026-10-08", ver="Checked: The National 2026-10-08"),
 "O06": dict(s="2026-01-13", status="Signed, ratifying", ver="Checked: ATB Legal UAE CEPA overview (2026)"),
 "O07": dict(ver="Checked: " + WTOL),
 "O08": dict(ver="Checked: " + WTOL),
 "O09": dict(status="In force", ver="Checked: " + WTOL),
 "O10": dict(s="2025-12-21", status="Signed, ratifying", latest="Signed at EAEU summit, St Petersburg, Dec 2025; awaiting EAEU ratifications", ver="Checked (month): EEC news, Jakarta Post 2025-12-23"),
 "O11": dict(s="2024-02-03", status="Signed, not in force", ver="Checked: ARIC (signed 2024, not yet in effect)", src=aric("thailand-sri-lanka-free-trade-agreement")),
 "O12": dict(f="2026-11-01", m={"SGP": "P"}, status="In force", latest="In force with Paraguay, Uruguay and Brazil first, Argentina from 2026-11-01", ver="Checked (Argentina EIF): Allen & Gledhill"),
 "O13": dict(f="2025-05-03", m={"SGP": "P"}, status="In force for at least one party", ver="Checked: " + WTOL),
}
FIELDS = ["id","short","name","grp","typ","partners","m","s","f","latest","status","prov","src","notes","ver"]
for i, r in enumerate(R):
    if r[0] in FIX:
        d = dict(zip(FIELDS, r)); d.update(FIX[r[0]]); R[i] = tuple(d[k] for k in FIELDS)

# Further bilateral FTAs from the WTO RTA-IS list (dates checked there)
for i, (cc, nm, short, partner, s, f, typ) in enumerate([
    ("SGP", "Türkiye-Singapore FTA", "TRSFTA", "Türkiye", "2015-11-14", "2017-10-01", "FTA"),
    ("MYS", "Türkiye-Malaysia FTA", "MTFTA", "Türkiye", "2014-04-17", "2015-08-01", "FTA (goods)"),
    ("THA", "Chile-Thailand FTA", "TCFTA", "Chile", "2013-10-04", "2015-11-05", "FTA"),
    ("THA", "India-Thailand Early Harvest Scheme", "ITFTA EHS", "India", "2003-10-09", "2004-09-01", "PTA (goods)"),
    ("IDN", "Indonesia-Mozambique PTA", "IM-PTA", "Mozambique", "2019-08-27", "2022-06-06", "PTA (goods)"),
    ("IDN", "Indonesia-Pakistan PTA", "IP-PTA", "Pakistan", "2012-02-03", "2013-09-01", "PTA (goods)"),
    ("IDN", "Indonesia-Chile CEPA", "IC-CEPA", "Chile", "2017-12-14", "2019-08-10", "CEPA (goods)"),
    ("VNM", "Vietnam-Chile FTA", "VCFTA", "Chile", "2011-11-11", "2014-01-01", "FTA (goods)"),
], 14):
    add(f"O{i:02d}", short, nm, "Other bilateral", typ, partner, {cc: "P"}, s, f, "", "In force", "G" if "goods" in typ else "G S I",
        "https://rtais.wto.org", "", "Checked: " + WTOL)

PROVS = [("G", "Goods"), ("S", "Services"), ("I", "Investment"), ("D", "Digital / e-commerce"), ("IP", "Intellectual property"),
         ("GP", "Govt procurement"), ("CS", "Competition / SOEs"), ("TSD", "Labour & environment"), ("ES", "Economic security / supply chain")]

EIF = {
    "M01": dict(BRN="2022-01-01", KHM="2022-01-01", LAO="2022-01-01", SGP="2022-01-01", THA="2022-01-01", VNM="2022-01-01",
                MYS="2022-03-18", IDN="2023-01-02", PHL="2023-06-02"),
    "M02": dict(SGP="2018-12-30", VNM="2019-01-14", MYS="2022-11-29", BRN="2023-07-12"),
    "A01": dict(BRN="1993-01-01", IDN="1993-01-01", MYS="1993-01-01", PHL="1993-01-01", SGP="1993-01-01", THA="1993-01-01",
                VNM="1995-07-28", LAO="1997-07-23", MMR="1997-07-23", KHM="1999-04-30"),
}

def write_xlsx(out):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    hdr_font = Font(bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor="1F4E79")
    fills = {"P": "C6EFCE", "S": "FFEB9C", "R": "F4B183", "N": "DDEBF7", "A": "E2D0F0"}

    def header(ws, cols, widths):
        ws.append(cols)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
            c = ws.cell(1, i)
            c.font = hdr_font; c.fill = hdr_fill; c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "C2"

    # README
    ws = wb.active; ws.title = "README"
    readme = [
        "SEA trade and cooperation agreements inventory (2026-12-20; generated by scripts/agreements.py in the scsea-dashboard repo)",
        "",
        "Scope: agreements that cover at least one of the 11 SEA economies (BRN KHM IDN LAO MYS MMR PHL SGP THA VNM TLS).",
        "Complete for ASEAN-internal, ASEAN+1, mega-regional, EU/EFTA/UK/US, Japan, Korea, China, India and Australia/NZ deals.",
        "Other bilateral deals (Middle East, Latin America, South Asia, EAEU) are a selection only. ADB ARIC and WTO RTA-IS list the full set.",
        "A few non-trade cooperation frameworks (CMIM, JETPs, ASEAN Power Grid) are included because they bear on structural change.",
        "",
        "Sheets",
        "  Agreements: one row per agreement or upgrade protocol. Upgrades get their own row so they can be used as separate events.",
        "  Membership: agreement x economy matrix. P = party, in force; S = signed, not yet in force; R = ratified but not applied (Myanmar in RCEP);",
        "              N = negotiating / framework only; A = accession in progress (Timor-Leste in ASEAN agreements, IDN/PHL in CPTPP).",
        "  Milestones: long table of dated events (signed, in force), one row per agreement x economy, ready for event studies.",
        "  Counts: number of agreements in force per economy by year (from Milestones).",
        "",
        "Provision columns (Goods ... Economic security) are a first-pass coding by Claude from agreement summaries, not from legal texts.",
        "For research use, replace them with the World Bank Deep Trade Agreements database (horizontal depth, 52 policy areas) or DESTA.",
        "",
        "Verification: 75 of 100 rows ('Checked ...') were confirmed on 2026-12-20 against the WTO RTA-IS list, ADB ARIC agreement pages or the source named.",
        "The other 25 ('From records') are older, well-documented agreements (AFTA, ACIA, ACFTA 2005/2015, JSEPA, BJEPA, CSFTA, IPEF, JETPs, etc.) not yet checked line by line.",
        "ACFTA 3.0 took effect on 2026-12-01; members are shown as S (signed) until each one's ratification is confirmed.",
        "",
        "Sources: WTO RTA-IS; ADB Asia Regional Integration Center FTA database; ASEAN Agreements database (agreement.asean.org);",
        "EC DG Trade, EFTA, USTR, MTI Singapore, DFAT/MFAT, Global Affairs Canada pages; news reports linked per row.",
    ]
    for line in readme:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 140

    # Agreements
    ws = wb.create_sheet("Agreements")
    cols = ["ID", "Short name", "Full name", "Group", "Type", "Non-SEA partners", "SEA parties (P)", "SEA signed/other",
            "Signed", "In force", "Latest milestone", "Status"] + [p[1] for p in PROVS] + ["Source", "Notes", "Verification"]
    header(ws, cols, [6, 18, 44, 16, 20, 26, 26, 20, 11, 11, 50, 18] + [8] * len(PROVS) + [40, 60, 26])
    for r in R:
        (id_, short, name, grp, typ, partners, m, s, f, latest, status, prov, src, notes, ver) = r
        provs = prov.split()
        parties = ", ".join(c for c in C if m.get(c) == "P")
        other = ", ".join(f"{c}:{m[c]}" for c in C if m.get(c) and m.get(c) != "P")
        ws.append([id_, short, name, grp, typ, partners, parties, other, s, f, latest, status] +
                  ["x" if p[0] in provs else "" for p in PROVS] + [src, notes, ver])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.auto_filter.ref = ws.dimensions

    # Membership
    ws = wb.create_sheet("Membership")
    header(ws, ["ID", "Short name", "Group", "Status"] + C, [6, 20, 16, 18] + [6] * len(C))
    for r in R:
        m = r[6]
        ws.append([r[0], r[1], r[3], r[10]] + [m.get(c, "") for c in C])
    for row in ws.iter_rows(min_row=2, min_col=5):
        for c in row:
            if c.value in fills:
                c.fill = PatternFill("solid", fgColor=fills[c.value])
            c.alignment = Alignment(horizontal="center")
    ws.auto_filter.ref = ws.dimensions

    # Milestones
    ws = wb.create_sheet("Milestones")
    header(ws, ["ID", "Short name", "Economy", "Event", "Date", "Group", "Type", "Partners"], [6, 20, 8, 12, 11, 16, 20, 30])
    ms = []
    for r in R:
        id_, short, _, grp, typ, partners, m, s, f = r[:9]
        for c in C:
            st = m.get(c, "")
            if not st or st in ("A",):
                continue
            if s and st in ("P", "S", "R"):
                ms.append([id_, short, c, "signed", s, grp, typ, partners])
            if st == "P":
                d = EIF.get(id_, {}).get(c, f)
                if d:
                    ms.append([id_, short, c, "in force", d, grp, typ, partners])
            if st == "N" and s:
                ms.append([id_, short, c, "framework", s, grp, typ, partners])
    ms.sort(key=lambda x: (x[2], x[4]))
    for row in ms:
        ws.append(row)
    ws.auto_filter.ref = ws.dimensions

    # Counts: trade agreements in force by economy-year (excl. superseded/policy/cooperation/unilateral)
    excl_groups = {"Cooperation (financial)", "Cooperation (energy)"}
    excl_types = {"Policy framework (non-binding)", "Unilateral preference"}
    meta = {r[0]: r for r in R}
    ws = wb.create_sheet("Counts")
    years = list(range(1990, 2027))
    header(ws, ["Year"] + C, [8] + [7] * len(C))
    for y in years:
        row = [y]
        for c in C:
            n = 0
            for x in ms:
                if x[2] != c or x[3] != "in force":
                    continue
                r = meta[x[0]]
                if r[3] in excl_groups or r[4] in excl_types:
                    continue
                if r[10] == "Superseded":
                    continue  # replaced by ATIGA/ATISA rows
                if int(x[4][:4]) <= y:
                    n += 1
            row.append(n)
        ws.append(row)
    ws.freeze_panes = "B2"
    ws.append([])
    ws.append(["Note: counts trade, digital and investment agreements in force (upgrade protocols count separately). Superseded AFTA-CEPT/AFAS, policy frameworks, EU GSP and cooperation rows are excluded, so pre-2010 intra-ASEAN coverage is understated."])

    wb.save(out)
    print(len(R), "agreements;", len(ms), "milestones")
    import collections
    print(collections.Counter(r[3] for r in R))


PARTNER_CODES = {"Australia": ["AUS"], "China": ["CHN"], "Japan": ["JPN"], "Korea": ["KOR"], "New Zealand": ["NZL"], "NZ": ["NZL"],
    "Hong Kong, China": ["HKG"], "India": ["IND"], "EU": ["EU", "DEU", "FRA", "NLD"], "UK": ["GBR"], "US": ["USA"], "Canada": ["CAN"]}
PAIR_SKIP_GROUPS = {"Cooperation (financial)", "Cooperation (energy)"}
PAIR_SKIP_TYPES = {"Policy framework (non-binding)", "Unilateral preference"}

def records():
    out = []
    for r in R:
        (id_, short, name, grp, typ, partners, m, s, f, latest, status, prov, src, notes, ver) = r
        pcs = []
        for p in [x.strip() for x in partners.split(";") if x.strip()]:
            pcs += PARTNER_CODES.get(p, [])
        mem = {}
        for c in C:
            st = m.get(c, "")
            if not st:
                continue
            e = {"s": st}
            if st == "P":
                e["f"] = EIF.get(id_, {}).get(c, f)
            mem[c] = e
        out.append(dict(id=id_, short=short, name=name, group=grp, type=typ, partners=partners, pc=pcs, signed=s, in_force=f,
                        latest=latest, status=status, prov=prov.split(), src=src, notes=notes, ver=ver, members=mem,
                        pair=grp not in PAIR_SKIP_GROUPS and typ not in PAIR_SKIP_TYPES))
    return out

def write_site(root):
    recs = records()
    d = os.path.join(root, "data")
    with open(os.path.join(d, "agreements.json"), "w") as fh:
        json.dump({"updated": UPDATED, "economies": C, "provisions": PROVS, "agreements": recs}, fh, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(d, "agreements.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "short_name", "name", "group", "type", "non_sea_partners", "signed", "in_force", "latest_milestone", "status",
                    "provisions", "source", "notes", "verification"])
        for a in recs:
            w.writerow([a["id"], a["short"], a["name"], a["group"], a["type"], a["partners"], a["signed"], a["in_force"], a["latest"],
                        a["status"], " ".join(a["prov"]), a["src"], a["notes"], a["ver"]])
    with open(os.path.join(d, "agreement_members.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "short_name", "economy", "status", "in_force"])
        for a in recs:
            for c, e in a["members"].items():
                w.writerow([a["id"], a["short"], c, e["s"], e.get("f", "")])
    print(len(recs), "agreements written to", d)

UPDATED = "2026-12-20"

if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    write_site(root)
    if "--xlsx" in sys.argv:
        write_xlsx(sys.argv[sys.argv.index("--xlsx") + 1])
