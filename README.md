# InvoiceDesk & Leistungsakten (SharePoint Online Companion-App)

Vollständige Companion-Web-App für **InvoiceDesk**, **Leistungsakten** und **Steuerakten (VZ)** auf Basis von **FastAPI + React/TypeScript + Microsoft Graph** (ohne PostgreSQL, speichert direkt in SharePoint Online).

## Enthaltene Module
- **InvoiceDesk (`#1E293B`):**
  - Arbeitsplatz-Übersicht / Dashboard
  - Posteingang & Einsortierung (absteigend nach Eingangsdatum; Original-Dateinamen bleiben unangetastet; Steuer immer mit VZ; Nachweise ohne Jahreszahlen)
  - Rechnungseingangsbuch (Duplettenprüfung, dynamische Belegarten, **ausschließlich manuelle SEPA-Freigabe**)
  - Ratenzahlungspläne (Generator, Buchung einzelner Raten, druckbares A4-PDF-Nachverfolgungsformular)
  - Kontoumsätze (CSV-Import mit SHA-256-Deduplizierung, **Vertrags-Abgleich-Sperre**)
  - SEPA-Zahlungsläufe (`pain.001.003.03` XML nur für manuell freigegebene Posten)
  - Vertragsakten (kategoriebasiert, periodische Rechnungen mit strukturierter Nr., Journal/PDF, einklappbare SharePoint-Ansicht, Split-Screen-Dokumentvorschau)
  - Liquiditätsplanung (30 / 60 / 90 Tage)
- **Leistungsakten (`#134E4A`):**
  - Fallakten (`F-YYYY-XXXX`) mit Personenwechsel (Haushalt / BG)
  - Bescheide, Monatsbeträge, Bescheidvergleich & Differenz-PDF
  - Rechtsbehelfe & Untätigkeits-Monitor (§ 88 SGG: 3 Mon. Widerspruch / 6 Mon. Antrag)
  - Fristen, Aufgaben & Fristenrechner (SGB X / AO inkl. +4T-Fiktion & § 193 BGB)
  - Zahlungen & Forderungen mit **personentreuer Übergabe an InvoiceDesk**
- **Steuer & Schriftverkehr (`#1B365D`):**
  - Steuerakten getrennt nach Veranlagungszeitraum (`VZ_YYYY`)
  - DIN-5008-Briefe, verlustfreies Gesamt-PDF, DOCX, EML (inkl. automatischem Journal-Eintrag & Sendebericht-/Versandnachweis-Upload für Fax/E-Mail)
  - 8 ReportLab-A4-PDF-Berichte, Audit-Protokoll & Nummernkreise
- **Bedienkomfort (Klassisch Enterprise):**
  - 9-Punkt-App-Switcher, `Strg+K`-Command-Palette, Kompakt-/Legacy-Ansicht-Umschalter, eigene In-App-Modals (kein `window.alert`/`confirm`/`prompt`), `tabular-nums`, 4px-Radien.

## Deployment in 3 Schritten
1. **SharePoint-Listen & Ordnerstruktur anlegen:**
   ```powershell
   .\sharepoint\01_Deploy-SharePoint-InvoiceDesk.ps1
   ```
   *(Verwendet `-DeviceLogin` mit der bestehenden App `PnP Vorgangsportal`.)*
2. **Image über GitHub Actions bauen:**
   Repository nach GitHub pushen — `.github/workflows/invoicedesk-portal-image.yml` baut automatisch `ghcr.io/<owner>/invoicedesk-portal:latest`.
3. **Als zweite Azure Container App (`idportal-web`) deployen:**
   ```powershell
   .\sharepoint\02_Deploy-ContainerApp.ps1 `
     -ResourceGroup "<RG>" `
     -EnvironmentName "<ENV>" `
     -Image "ghcr.io/<owner>/invoicedesk-portal:latest" `
     -TenantId "<TENANT_ID>" `
     -ClientId "<CLIENT_ID>" `
     -ClientSecret "<CLIENT_SECRET>"
   ```

## Umgebungsvariablen
- `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET`
- `SP_SITE_HOST` (Standard: `familiefreiheit.sharepoint.com`)
- `SP_SITE_PATH` (Standard: `/sites/invoicedesk-portal`)
- Optional für Briefkopf/SEPA: `SENDER_NAME`, `SENDER_STREET`, `SENDER_ZIP_CITY`, `SENDER_EMAIL`, `SENDER_IBAN`, `SENDER_BIC`
