# Power Automate (Standard M365) & Microsoft Purview Konzept (0 € Zusatzkosten)

Alle Bausteine sind in **Microsoft 365 Business Premium** enthalten (keine Premium-Connectoren erforderlich).

## 1. Flow A: OneDrive-Scan-Dropzone → Posteingang (Standard-Connector)
- **Trigger:** *Wenn eine Datei erstellt wird (OneDrive for Business)* in `/Scans_Eingang`
- **Aktion 1:** *Dateiinhalt abrufen*
- **Aktion 2:** *Datei erstellen (SharePoint)* in `https://familiefreiheit.sharepoint.com/sites/invoicedesk-portal`, Bibliothek `Ablage`, Ordner `Posteingang` — **Original-Dateiname (`File name`) unverändert übernehmen!**
- **Aktion 3:** *Nachricht in einem Chat oder Kanal posten (Microsoft Teams)*: Hinweis „Neues Dokument im Posteingang“.

## 2. Flow B: Tägliche Fristen- & § 88 SGG-Prüfung (07:30 Uhr, CET)
- **Trigger:** *Wiederholung (Täglich, 07:30, Europe/Berlin)*
- **Aktion 1:** *Elemente abrufen (SharePoint)* aus `Fristen_Aufgaben` (`Status eq 'Offen'`)
- **Aktion 2:** Filter auf `FaelligAm <= addDays(utcNow(), 7)`
- **Aktion 3:** Falls Treffer > 0:
  - *E-Mail senden (Office 365 Outlook)* mit Übersicht
  - *Adaptive Card an Microsoft Teams-Kanal* senden
  - Optional: *Aufgabe erstellen (Microsoft To Do)* in Liste **InvoiceDesk & Leistungsakten**

## 3. Flow C: E-Mail-Anhänge automatisch in den Posteingang
- **Trigger:** *Wenn eine neue E-Mail eintrifft (Office 365 Outlook)* mit *Nur mit Anlagen = Ja* (Ordner z. B. `Posteingang_Belege`)
- **Aktion:** Für jeden Anhang → *Datei erstellen (SharePoint)* in `Ablage/Posteingang` (**Dateiname unverändert!**)

## 4. Microsoft Purview Aufbewahrungslabels (in M365 Business Premium enthalten)
| Label | Aufbewahrungsdauer | Anwendung auf |
| :--- | :--- | :--- |
| **ID-Steuer-10J** | 10 Jahre (§ 147 AO) | `Ablage/Steuerakten`, `Ablage/Rechnungen` |
| **ID-Vertrag-6J** | 6 Jahre nach Vertragsende | `Ablage/Vertragsakten` |
| **LA-Titel-30J** | 30 Jahre | `Ablage/Leistungsakten` (endgültige Bescheide, Urteile, Titel) |
| **ID-Korrespondenz-6J** | 6 Jahre | `Ablage/Schriftverkehr` |

## 5. Azure Free Tier Kostenübersicht (0 € / Monat im Privatbetrieb)
| Dienst | Kostenfreies Kontingent | Nutzung im Portal |
| :--- | :--- | :--- |
| **Azure Container Apps** | 180.000 vCPU-s, 360.000 GiB-s, 2 Mio. Anfragen/Mon. (*Always Free*) | Hosting `idportal-web` mit `min-replicas 0` |
| **Azure AI Document Intelligence (F0)** | **500 Seiten/Monat** (*Always Free*) | Strukturierte Rechnung-/OCR-Erkennung |
| **Azure Monitor / App Insights** | **5 GB Daten/Monat** (*Always Free*) | Fehlerprotokolle & Telemetrie |
| **Entra ID P1 / Outlook / To Do / Teams** | Enthalten in **M365 Business Premium** | SSO, Mail-Import, Fristenkalender, Aufgaben, Alerts |
