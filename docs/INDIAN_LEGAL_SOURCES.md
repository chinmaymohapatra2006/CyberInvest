# Authoritative Indian Legal Sources & Verification Ledger

All baseline legal entries trace to official statutory portals registered in `LegalSourceRegistry`:

- `INDIA_CODE` (`https://www.indiacode.nic.in`) — BNS 2023 (`Act No. 45 of 2023`), BNSS 2023 (`Act No. 46 of 2023`), BSA 2023 (`Act No. 47 of 2023`), IT Act 2000, IPC 1860 (historical repealed).
- `MEITY` (`https://www.meity.gov.in`) — Information Technology Act provisions (`66`, `66C`, `66D`, `66E`, `67`, `69`, `79`).
- `FIU_IND` (`https://fiuindia.gov.in`) — Prevention of Money-Laundering Act, 2002 (`Sec 3`).
- `DOT` (`https://dot.gov.in`) — Telecommunications Act, 2023 (`Sec 3(7)` KYC / subscriber identification; `status = PARTIALLY_COMMENCED`).
- `EGAZETTE` (`https://egazette.gov.in`), `MHA` (`https://www.mha.gov.in`), `TRAI` (`https://www.trai.gov.in`).

## Verbatim Text vs. Curated Summary Distinction

Every stored `LegalProvisionVersionModel` records `is_verbatim_text` and `verification_status`:
- The offline baseline package marks entries `VERIFIED_OFFICIAL_SUMMARY` (`is_verbatim_text = False`) so summaries of statutory provisions are **never** presented as exact verbatim statutory text.
- Full official Gazette text can be added only through integrity-verified update packages signed by an authorized administrator.
