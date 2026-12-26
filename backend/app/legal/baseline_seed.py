"""Curated offline Indian Cybercrime Legal Reference baseline package.

All entries explicitly distinguish summarized official references
(verification_status='VERIFIED_OFFICIAL_SUMMARY', is_verbatim_text=False) from
full Gazette wording, and point strictly to official India Code / eGazette / DoT URLs.
"""

from __future__ import annotations

from typing import Any

from app.legal.package_security import (
    compute_integrity_seal,
    compute_manifest_sha256,
    compute_provision_sha256,
)


def build_baseline_legal_package() -> dict[str, Any]:
    """Construct integrity-sealed offline baseline legal reference package."""
    acts: list[dict[str, Any]] = [
        {
            "act_code": "BNS",
            "act_name": "Bharatiya Nyaya Sanhita, 2023",
            "short_name": "BNS 2023",
            "act_number": "Act No. 45 of 2023",
            "enactment_year": 2023,
            "commencement_date": "2024-07-01",
            "repealed_date": None,
            "repeals_act_code": "IPC",
            "status": "IN_FORCE",
            "authority_code": "INDIA_CODE",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/20062",
        },
        {
            "act_code": "IPC",
            "act_name": "Indian Penal Code, 1860 (Repealed Historical Reference)",
            "short_name": "IPC 1860 (Repealed)",
            "act_number": "Act No. 45 of 1860",
            "enactment_year": 1860,
            "commencement_date": "1862-01-01",
            "repealed_date": "2024-06-30",
            "repeals_act_code": None,
            "status": "REPEALED",
            "authority_code": "INDIA_CODE",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/2263",
        },
        {
            "act_code": "BNSS",
            "act_name": "Bharatiya Nagarik Suraksha Sanhita, 2023",
            "short_name": "BNSS 2023",
            "act_number": "Act No. 46 of 2023",
            "enactment_year": 2023,
            "commencement_date": "2024-07-01",
            "repealed_date": None,
            "repeals_act_code": "CRPC",
            "status": "IN_FORCE",
            "authority_code": "INDIA_CODE",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/20099",
        },
        {
            "act_code": "BSA",
            "act_name": "Bharatiya Sakshya Adhiniyam, 2023",
            "short_name": "BSA 2023",
            "act_number": "Act No. 47 of 2023",
            "enactment_year": 2023,
            "commencement_date": "2024-07-01",
            "repealed_date": None,
            "repeals_act_code": "IEA",
            "status": "IN_FORCE",
            "authority_code": "INDIA_CODE",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/20063",
        },
        {
            "act_code": "IT_ACT",
            "act_name": "Information Technology Act, 2000 (as amended by IT Amendment Act, 2008)",
            "short_name": "IT Act 2000",
            "act_number": "Act No. 21 of 2000",
            "enactment_year": 2000,
            "commencement_date": "2000-10-17",
            "repealed_date": None,
            "repeals_act_code": None,
            "status": "IN_FORCE",
            "authority_code": "MEITY",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/1999",
        },
        {
            "act_code": "PMLA",
            "act_name": "Prevention of Money-Laundering Act, 2002",
            "short_name": "PMLA 2002",
            "act_number": "Act No. 15 of 2003",
            "enactment_year": 2003,
            "commencement_date": "2005-07-01",
            "repealed_date": None,
            "repeals_act_code": None,
            "status": "IN_FORCE",
            "authority_code": "FIU_IND",
            "official_url": "https://www.indiacode.nic.in/handle/123456789/2036",
        },
        {
            "act_code": "TELECOM_ACT",
            "act_name": "Telecommunications Act, 2023 & DoT Regulatory Directions",
            "short_name": "Telecom Act 2023",
            "act_number": "Act No. 44 of 2023",
            "enactment_year": 2023,
            "commencement_date": "2024-06-26",
            "repealed_date": None,
            "repeals_act_code": None,
            "status": "PARTIALLY_COMMENCED",
            "authority_code": "DOT",
            "official_url": "https://dot.gov.in",
        },
    ]

    raw_provisions: list[dict[str, Any]] = [
        {
            "act_code": "BNS",
            "section_number": "318",
            "heading": "Cheating",
            "topic_tags": ["cheating", "financial_fraud", "online_scam"],
            "keywords": "cheating dishonest inducement delivery of property 420 ipc equivalent",
            "version_identifier": "BNS-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Defines cheating and dishonestly inducing "
                "delivery of property (replacing erstwhile IPC Sections 415, 417, 418, and 420 "
                "effective 2024-07-01). Requires proof of deception plus fraudulent or dishonest "
                "inducement; Section 318(4) covers cheating inducing property delivery."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "Commenced 2024-07-01 replacing IPC Sec 415-420.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20062",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "BNS",
            "section_number": "319",
            "heading": "Cheating by personation",
            "topic_tags": ["impersonation", "online_scam", "identity_fraud"],
            "keywords": "personation pretending another person fake account 419 ipc",
            "version_identifier": "BNS-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Defines cheating by pretending to be another "
                "person or substituting one person for another (replacing erstwhile IPC Sections "
                "416 and 419 effective 2024-07-01)."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "Commenced 2024-07-01 replacing IPC Sec 416/419.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20062",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "BNS",
            "section_number": "308",
            "heading": "Extortion",
            "topic_tags": ["extortion", "cyber_blackmail", "threat"],
            "keywords": "extortion fear of injury ransom sextortion cyber blackmail",
            "version_identifier": "BNS-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Covers intentionally putting any person in fear "
                "of injury to dishonestly induce delivery of property or valuable security "
                "(replacing erstwhile IPC Sec 383/384 effective 2024-07-01)."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "Commenced 2024-07-01.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20062",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IPC",
            "section_number": "420",
            "heading": (
                "Cheating and dishonestly inducing delivery of property (Historical Repealed)"
            ),
            "topic_tags": ["cheating", "financial_fraud", "historical"],
            "keywords": "ipc 420 historical pre july 2024 cheating property delivery",
            "version_identifier": "IPC-1860-REPEALED-2024",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Historical pre-2024-07-01 provision: Legacy IPC cheating offence repealed by "
                "BNS Section 318 effective 2024-07-01. Potentially applicable only for incidents "
                "committed prior to 2024-07-01 subject to BNSS Section 531 savings."
            ),
            "effective_from": "1862-01-01",
            "effective_to": "2024-06-30",
            "amendment_note": "Repealed effective 2024-07-01 upon BNS commencement.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/2263",
            "repealed_or_superseded": True,
        },
        {
            "act_code": "BNSS",
            "section_number": "94",
            "heading": (
                "Summons to produce document or other thing (incl. electronic communication)"
            ),
            "topic_tags": ["investigation_procedure", "electronic_evidence", "summons"],
            "keywords": "bnss 94 notice produce document cdr ipdr bank electronic communication",
            "version_identifier": "BNSS-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Empowers police officers-in-charge or courts "
                "to issue written/electronic orders compelling production of documents, "
                "electronic communication, or communication devices needed for investigation "
                "(replaces erstwhile CrPC Section 91 effective 2024-07-01)."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "Explicitly includes electronic communication effective 2024-07-01.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20099",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "BNSS",
            "section_number": "105",
            "heading": "Recording of search and seizure through audio-video electronic means",
            "topic_tags": ["investigation_procedure", "search_seizure", "digital_forensics"],
            "keywords": "bnss 105 search seizure audio video recording hash witness",
            "version_identifier": "BNSS-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Mandates audio-video electronic recording of "
                "searches, seizure list preparation, and prompt forwarding to Magistrate "
                "effective 2024-07-01."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "New procedural safeguard commenced 2024-07-01.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20099",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "BSA",
            "section_number": "63",
            "heading": "Admissibility of electronic records",
            "topic_tags": ["electronic_evidence", "admissibility", "certificate", "sha256"],
            "keywords": "bsa 63 65b certificate hash value electronic record cdr bank log",
            "version_identifier": "BSA-2023-ORIG",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Governs admissibility of electronic outputs "
                "and requires compliance certificate identifying device specifications and "
                "hash values (replaces erstwhile Indian Evidence Act Sec 65B effective 2024-07-01)."
            ),
            "effective_from": "2024-07-01",
            "effective_to": None,
            "amendment_note": "Commenced 2024-07-01 introducing explicit hash-value certificate.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "INDIA_CODE",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/20063",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "66",
            "heading": "Computer related offences",
            "topic_tags": ["hacking", "unauthorized_access", "cybercrime"],
            "keywords": "it act 66 hacking dishonest access computer resource data damage",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of MeitY / India Code provision (amended by Act 10 of 2009): "
                "Criminalizes acts listed in Section 43 (unauthorized computer access, data "
                "download/theft, malware introduction, disruption) done dishonestly or "
                "fraudulently."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Substituted by IT (Amendment) Act, 2008 (effective 2009-10-27).",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "66C",
            "heading": "Punishment for identity theft",
            "topic_tags": ["identity_theft", "password", "otp", "financial_fraud"],
            "keywords": "it act 66c identity theft electronic signature password unique id sim upi",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Penalizes fraudulently or dishonestly making "
                "use of the electronic signature, password, or unique identification feature "
                "of any other person (inserted by IT Amendment Act, 2008)."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Inserted by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "66D",
            "heading": "Punishment for cheating by personation by using computer resource",
            "topic_tags": ["impersonation", "phishing", "online_scam", "financial_fraud"],
            "keywords": "it act 66d phishing impersonation spoof call fake upi bank scam",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Penalizes cheating by personation using "
                "any communication device or computer resource (inserted by IT Amendment 2008)."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Inserted by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "66E",
            "heading": "Punishment for violation of privacy",
            "topic_tags": ["privacy", "image_abuse"],
            "keywords": "it act 66e privacy capture transmit private area image",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Penalizes intentionally or knowingly capturing, "
                "publishing, or transmitting the image of a private area of any person without "
                "consent under circumstances violating privacy."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Inserted by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "67",
            "heading": (
                "Punishment for publishing or transmitting obscene material in electronic form"
            ),
            "topic_tags": ["obscene_content", "publication"],
            "keywords": "it act 67 obscene electronic form publish transmit",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Penalizes publishing or transmitting obscene "
                "electronic material appealing to prurient interest."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Amended by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "69",
            "heading": "Power to issue directions for interception, monitoring or decryption",
            "topic_tags": ["interception", "lawful_access", "telecom"],
            "keywords": "it act 69 lawful interception monitoring decryption rules 2009",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Governs competent authority directions for "
                "lawful interception, monitoring, or decryption of computer resource data "
                "subject to statutory safeguards and 2009 Safeguard Rules."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Substituted by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "IT_ACT",
            "section_number": "79",
            "heading": "Exemption from liability of intermediary in certain cases",
            "topic_tags": ["intermediary", "due_diligence", "takedown"],
            "keywords": "it act 79 intermediary safe harbour notice takedown isp platform",
            "version_identifier": "ITACT-2008-AMENDED",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of India Code provision: Conditional safe-harbour exemption for "
                "intermediaries subject to due diligence rules and expeditious disablement upon "
                "lawful government/court notice."
            ),
            "effective_from": "2009-10-27",
            "effective_to": None,
            "amendment_note": "Substituted by IT (Amendment) Act, 2008.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "MEITY",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/1999",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "PMLA",
            "section_number": "3",
            "heading": "Offence of money-laundering",
            "topic_tags": ["money_laundering", "financial_fraud", "proceeds_of_crime"],
            "keywords": "pmla section 3 laundering proceeds of crime concealment layering",
            "version_identifier": "PMLA-2019-FINANCE",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of PMLA / India Code provision: Defines offence of directly or "
                "indirectly attempting to indulge in or assisting processes connected with "
                "proceeds of a scheduled predicate offence."
            ),
            "effective_from": "2005-07-01",
            "effective_to": None,
            "amendment_note": "Includes Explanation inserted by Finance (No. 2) Act, 2019.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "FIU_IND",
            "official_source_url": "https://www.indiacode.nic.in/handle/123456789/2036",
            "repealed_or_superseded": False,
        },
        {
            "act_code": "TELECOM_ACT",
            "section_number": "3(7)",
            "heading": "Verifiable biometric-based identification & telecom SIM KYC compliance",
            "topic_tags": ["telecom", "kyc", "caf", "sim_verification"],
            "keywords": "telecom act 2023 sim kyc caf biometric subscriber verification dot",
            "version_identifier": "TELECOM-2023-2026-COMM",
            "statutory_text": None,
            "is_verbatim_text": False,
            "summary_text": (
                "Summary of DoT / Gazette notification: Requires authorised entities providing "
                "telecommunication services to identify users via verifiable identification "
                "mechanisms in line with DoT KYC directions. Verify section-wise commencement date."
            ),
            "effective_from": "2026-08-21",
            "effective_to": None,
            "amendment_note": "Partially commenced via staggered DoT Gazette notifications.",
            "verification_status": "VERIFIED_OFFICIAL_SUMMARY",
            "authority_code": "DOT",
            "official_source_url": "https://dot.gov.in",
            "repealed_or_superseded": False,
        },
    ]

    for prov in raw_provisions:
        prov["provision_sha256"] = compute_provision_sha256(prov)

    package: dict[str, Any] = {
        "package_version": "legal-in-cyber-v1.0.0",
        "title": "India Cybercrime Baseline Reference Package (Offline Summary Edition)",
        "created_at": "2026-12-27T00:00:00+00:00",
        "source_verified_at": "2026-12-27T00:00:00+00:00",
        "acts": acts,
        "provisions": raw_provisions,
    }
    manifest_hash = compute_manifest_sha256(package)
    package["manifest_sha256"] = manifest_hash
    package["integrity_seal"] = compute_integrity_seal(manifest_hash, package["package_version"])
    return package
