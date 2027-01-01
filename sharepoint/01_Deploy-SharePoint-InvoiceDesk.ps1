<#
.SYNOPSIS
    Provisioniert alle SharePoint-Listen, Spalten, Lookups, Dokumentbibliotheken und Ordner
    für die Website "InvoiceDesk & Leistungsakten" (https://familiefreiheit.sharepoint.com/sites/invoicedesk-portal).
.NOTES
    Nutzt die erprobten Tenant-Workarounds:
    - Bestehende Entra-ID-App "PnP Vorgangsportal" (ClientId: 24a586d5-0508-48b8-b3d6-3e73396656f8) mit -DeviceLogin
    - Add-PnPField statt Add-PnPFieldFromXml ohne GUID
    - SchemaXml-Nachbearbeitung für MaxLength / Format="DateOnly" / LCID="1031" / NumLines
    - Get-PnPList -Identity $Title vor Set-PnPList
#>
param(
    [string]$SiteUrl = "https://familiefreiheit.sharepoint.com/sites/invoicedesk-portal",
    [string]$ClientId = "24a586d5-0508-48b8-b3d6-3e73396656f8",
    [string]$Tenant = "familiefreiheit.onmicrosoft.com"
)

$ErrorActionPreference = "Stop"
Write-Host "Verbinde mit $SiteUrl (Device-Login) ..." -ForegroundColor Cyan
Connect-PnPOnline -Url $SiteUrl -ClientId $ClientId -Tenant $Tenant -DeviceLogin

function Ensure-Library([string]$Title) {
    $lib = Get-PnPList -Identity $Title -ErrorAction SilentlyContinue
    if (-not $lib) {
        New-PnPList -Title $Title -Template DocumentLibrary -OnQuickLaunch | Out-Null
        $lib = Get-PnPList -Identity $Title
        Write-Host "[+] Bibliothek erstellt: $Title" -ForegroundColor Green
    } else {
        Write-Host "[=] Bibliothek vorhanden: $Title" -ForegroundColor Gray
    }
    return $lib
}

function Ensure-List([string]$Title) {
    $lst = Get-PnPList -Identity $Title -ErrorAction SilentlyContinue
    if (-not $lst) {
        New-PnPList -Title $Title -Template GenericList -OnQuickLaunch | Out-Null
        $lst = Get-PnPList -Identity $Title
        Write-Host "[+] Liste erstellt: $Title" -ForegroundColor Green
    } else {
        Write-Host "[=] Liste vorhanden: $Title" -ForegroundColor Gray
    }
    return $lst
}

function Ensure-Field([string]$ListTitle, [string]$InternalName, [string]$DisplayName, [string]$Type, [string[]]$Choices = @(), [int]$MaxLength = 255, [int]$NumLines = 6) {
    $existing = Get-PnPField -List $ListTitle -Identity $InternalName -ErrorAction SilentlyContinue
    if ($existing) { return }
    $params = @{
        List = $ListTitle
        DisplayName = $DisplayName
        InternalName = $InternalName
        Type = $Type
        AddToDefaultView = $false
    }
    if ($Type -eq "Choice" -and $Choices.Count -gt 0) {
        $params["Choices"] = $Choices
    }
    Add-PnPField @params | Out-Null
    $f = Get-PnPField -List $ListTitle -Identity $InternalName
    [xml]$xml = $f.SchemaXml
    if ($Type -eq "Text") { $xml.Field.SetAttribute("MaxLength", "$MaxLength") }
    if ($Type -eq "Note") { $xml.Field.SetAttribute("NumLines", "$NumLines"); $xml.Field.SetAttribute("RichText", "FALSE") }
    if ($Type -eq "DateTime") { $xml.Field.SetAttribute("Format", "DateOnly") }
    if ($Type -eq "Currency") { $xml.Field.SetAttribute("LCID", "1031") }
    if ($Type -eq "Choice") { $xml.Field.SetAttribute("FillInChoice", "TRUE") }
    $f.SchemaXml = $xml.OuterXml
    $f.Update()
    Invoke-PnPQuery
}

function Ensure-Lookup([string]$ListTitle, [string]$InternalName, [string]$DisplayName, [string]$TargetListTitle) {
    $existing = Get-PnPField -List $ListTitle -Identity $InternalName -ErrorAction SilentlyContinue
    if ($existing) { return }
    $target = Get-PnPList -Identity $TargetListTitle
    Add-PnPField -List $ListTitle -DisplayName $DisplayName -InternalName $InternalName -Type Lookup | Out-Null
    $f = Get-PnPField -List $ListTitle -Identity $InternalName
    [xml]$xml = $f.SchemaXml
    $xml.Field.SetAttribute("List", "{$($target.Id.ToString())}")
    $xml.Field.SetAttribute("ShowField", "Title")
    $f.SchemaXml = $xml.OuterXml
    $f.Update()
    Invoke-PnPQuery
}

# 1. Dokumentbibliotheken & Ordnerstruktur
Ensure-Library "Ablage" | Out-Null
Ensure-Library "System" | Out-Null

$ablageOrdner = @(
    "Ablage/Posteingang", "Ablage/Rechnungen", "Ablage/Vertragsakten",
    "Ablage/Leistungsakten", "Ablage/Steuerakten", "Ablage/Schriftverkehr",
    "Ablage/Schriftverkehr/Versandnachweise", "Ablage/Ausgang", "Ablage/Ausgang/SEPA",
    "Ablage/Archiv", "Ablage/Portal_Paket"
)
foreach ($p in $ablageOrdner) {
    Resolve-PnPFolder -SiteRelativePath $p | Out-Null
}

# 2. Alle 16 Fachlisten
$lists = @(
    "Personen_Haushalte", "Beteiligte_Kontakte", "Nummernkreise",
    "Rechnungen", "Ratenplaene", "Kontoumsaetze", "SEPA_Zahlungslaeufe",
    "Vertragsakten", "Leistungsakten", "Bescheide", "Rechtsbehelfe",
    "Fristen_Aufgaben", "Zahlungen_Forderungen", "Schriftverkehr_Journal",
    "Steuerakten", "Protokoll_Audit"
)
foreach ($l in $lists) { Ensure-List $l | Out-Null }

# 3. Spalten (Kernfelder je Liste)
Ensure-Field "Personen_Haushalte" "Kuerzel" "Kürzel" "Text" -MaxLength 20
Ensure-Field "Personen_Haushalte" "Typ" "Typ" "Choice" @("Person", "Haushalt", "Bedarfsgemeinschaft")
Ensure-Field "Personen_Haushalte" "Rolle" "Rolle" "Text"
Ensure-Field "Personen_Haushalte" "Haushalt" "Haushalt" "Text"
Ensure-Field "Personen_Haushalte" "Geburtsdatum" "Geburtsdatum" "DateTime"
Ensure-Field "Personen_Haushalte" "SteuerId" "Steuer-ID" "Text"
Ensure-Field "Personen_Haushalte" "StandardIban" "Standard-IBAN" "Text"
Ensure-Field "Personen_Haushalte" "StandardBic" "Standard-BIC" "Text"
Ensure-Field "Personen_Haushalte" "Email" "E-Mail" "Text"
Ensure-Field "Personen_Haushalte" "Aktiv" "Aktiv" "Boolean"
Ensure-Field "Personen_Haushalte" "Notizen" "Notizen" "Note"

Ensure-Field "Beteiligte_Kontakte" "Art" "Art" "Choice" @("Behörde", "Gläubiger / Anbieter", "Arbeitgeber", "Vermieter", "Gericht / Anwalt", "Versicherung", "Sonstiges")
Ensure-Field "Beteiligte_Kontakte" "Kategorie" "Kategorie" "Text"
Ensure-Field "Beteiligte_Kontakte" "Kundennummer" "Kundennummer" "Text"
Ensure-Field "Beteiligte_Kontakte" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Beteiligte_Kontakte" "Anschrift" "Anschrift" "Note" -NumLines 4
Ensure-Field "Beteiligte_Kontakte" "Email" "E-Mail" "Text"
Ensure-Field "Beteiligte_Kontakte" "Telefon" "Telefon" "Text"
Ensure-Field "Beteiligte_Kontakte" "Fax" "Fax" "Text"
Ensure-Field "Beteiligte_Kontakte" "Iban" "IBAN" "Text"
Ensure-Field "Beteiligte_Kontakte" "Bic" "BIC" "Text"
Ensure-Field "Beteiligte_Kontakte" "Notizen" "Notizen" "Note"

Ensure-Field "Nummernkreise" "Praefix" "Präfix" "Text"
Ensure-Field "Nummernkreise" "Jahr" "Jahr" "Number"
Ensure-Field "Nummernkreise" "AktuelleNummer" "Aktuelle Nummer" "Number"
Ensure-Field "Nummernkreise" "Stellen" "Stellen" "Number"

Ensure-Field "Vertragsakten" "AktenNr" "Akten-Nr." "Text"
Ensure-Field "Vertragsakten" "Kategorie" "Kategorie" "Choice" @("Wohnen", "Einkommen", "Familie", "Finanzen", "Versicherungen", "Ausweise", "Gesundheit", "Sonstiges")
Ensure-Field "Vertragsakten" "TypId" "Typ-ID" "Text"
Ensure-Field "Vertragsakten" "Vertragsart" "Vertragsart" "Text"
Ensure-Field "Vertragsakten" "Partner" "Partner" "Text"
Ensure-Field "Vertragsakten" "Vertragsnummer" "Vertragsnummer" "Text"
Ensure-Field "Vertragsakten" "Kundennummer" "Kundennummer" "Text"
Ensure-Field "Vertragsakten" "Status" "Status" "Choice" @("Aktiv", "Gekündigt", "Beendet", "Ruhend", "In Prüfung", "Archiviert")
Ensure-Field "Vertragsakten" "Beginn" "Beginn" "DateTime"
Ensure-Field "Vertragsakten" "Ende" "Ende" "DateTime"
Ensure-Field "Vertragsakten" "KuendigungsfristMonate" "Kündigungsfrist (Mon.)" "Number"
Ensure-Field "Vertragsakten" "AutoVerlaengerung" "Auto-Verlängerung" "Boolean"
Ensure-Field "Vertragsakten" "Betrag" "Betrag" "Currency"
Ensure-Field "Vertragsakten" "Intervall" "Intervall" "Choice" @("monatlich", "vierteljährlich", "halbjährlich", "jährlich", "einmalig")
Ensure-Field "Vertragsakten" "Zahlungsart" "Zahlungsart" "Text"
Ensure-Field "Vertragsakten" "NaechsteRechnungAm" "Nächste Rechnung am" "DateTime"
Ensure-Field "Vertragsakten" "OrdnerPfad" "Ordnerpfad" "Text"
Ensure-Field "Vertragsakten" "AkteOrdnerUrl" "Ordner-URL" "URL"
Ensure-Field "Vertragsakten" "Notizen" "Notizen" "Note"
Ensure-Lookup "Vertragsakten" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Vertragsakten" "Beteiligter" "Beteiligter" "Beteiligte_Kontakte"

Ensure-Field "Leistungsakten" "AktenNr" "Akten-Nr." "Text"
Ensure-Field "Leistungsakten" "Leistungsart" "Leistungsart" "Text"
Ensure-Field "Leistungsakten" "Rechtsgebiet" "Rechtsgebiet" "Text"
Ensure-Field "Leistungsakten" "Behoerde" "Behörde" "Text"
Ensure-Field "Leistungsakten" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Leistungsakten" "Status" "Status" "Choice" @("Antrag gestellt", "In Prüfung", "Nachforderung offen", "Bewilligt", "Teilbewilligt", "Abgelehnt", "Widerspruch", "Klage", "Abgeschlossen", "Archiviert")
Ensure-Field "Leistungsakten" "AntragAm" "Antrag am" "DateTime"
Ensure-Field "Leistungsakten" "BwzVon" "BWZ von" "DateTime"
Ensure-Field "Leistungsakten" "BwzBis" "BWZ bis" "DateTime"
Ensure-Field "Leistungsakten" "BetragMonat" "Betrag / Monat" "Currency"
Ensure-Field "Leistungsakten" "Prioritaet" "Priorität" "Choice" @("Niedrig", "Normal", "Hoch", "Kritisch")
Ensure-Field "Leistungsakten" "OrdnerPfad" "Ordnerpfad" "Text"
Ensure-Field "Leistungsakten" "AkteOrdnerUrl" "Ordner-URL" "URL"
Ensure-Field "Leistungsakten" "Notizen" "Notizen" "Note"
Ensure-Lookup "Leistungsakten" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Leistungsakten" "Beteiligter" "Beteiligter" "Beteiligte_Kontakte"

Ensure-Field "Steuerakten" "AktenNr" "Akten-Nr." "Text"
Ensure-Field "Steuerakten" "VZ" "Veranlagungszeitraum" "Text"
Ensure-Field "Steuerakten" "Steuerart" "Steuerart" "Text"
Ensure-Field "Steuerakten" "Finanzamt" "Finanzamt" "Text"
Ensure-Field "Steuerakten" "Steuernummer" "Steuernummer" "Text"
Ensure-Field "Steuerakten" "Status" "Status" "Choice" @("In Vorbereitung", "Eingereicht", "Rückfrage Finanzamt", "Bescheid ergangen", "Einspruch", "Bescheid bestandskräftig", "Abgeschlossen", "Archiviert")
Ensure-Field "Steuerakten" "AbgabefristAm" "Abgabefrist" "DateTime"
Ensure-Field "Steuerakten" "EingereichtAm" "Eingereicht am" "DateTime"
Ensure-Field "Steuerakten" "BescheidAm" "Bescheid am" "DateTime"
Ensure-Field "Steuerakten" "ErgebnisBetrag" "Ergebnis (€)" "Currency"
Ensure-Field "Steuerakten" "OrdnerPfad" "Ordnerpfad" "Text"
Ensure-Field "Steuerakten" "AkteOrdnerUrl" "Ordner-URL" "URL"
Ensure-Field "Steuerakten" "Notizen" "Notizen" "Note"
Ensure-Lookup "Steuerakten" "Person" "Person" "Personen_Haushalte"

Ensure-Field "SEPA_Zahlungslaeufe" "Ausfuehrungsdatum" "Ausführungsdatum" "DateTime"
Ensure-Field "SEPA_Zahlungslaeufe" "AnzahlPosten" "Anzahl Posten" "Number"
Ensure-Field "SEPA_Zahlungslaeufe" "Gesamtsumme" "Gesamtsumme" "Currency"
Ensure-Field "SEPA_Zahlungslaeufe" "Status" "Status" "Text"
Ensure-Field "SEPA_Zahlungslaeufe" "XmlDateiname" "XML-Dateiname" "Text"
Ensure-Field "SEPA_Zahlungslaeufe" "DriveItemId" "DriveItem-ID" "Text"
Ensure-Lookup "SEPA_Zahlungslaeufe" "Person" "Person" "Personen_Haushalte"

Ensure-Field "Rechnungen" "RechnungsNr" "Rechnungs-Nr. (intern)" "Text"
Ensure-Field "Rechnungen" "Belegart" "Belegart" "Text"
Ensure-Field "Rechnungen" "Glaeubiger" "Gläubiger" "Text"
Ensure-Field "Rechnungen" "Rechnungsnummer" "Externe Rechnungsnummer" "Text"
Ensure-Field "Rechnungen" "Rechnungsdatum" "Rechnungsdatum" "DateTime"
Ensure-Field "Rechnungen" "FaelligAm" "Fällig am" "DateTime"
Ensure-Field "Rechnungen" "Betrag" "Betrag" "Currency"
Ensure-Field "Rechnungen" "Status" "Status" "Choice" @("Offen", "In Prüfung", "Freigegeben", "Im Zahlungslauf", "Bezahlt", "Mahnung", "Ratenzahlung", "Storniert")
Ensure-Field "Rechnungen" "SepaFreigegeben" "SEPA freigegeben" "Boolean"
Ensure-Field "Rechnungen" "SepaFreigabeAm" "SEPA-Freigabe am" "DateTime"
Ensure-Field "Rechnungen" "Iban" "IBAN" "Text"
Ensure-Field "Rechnungen" "Bic" "BIC" "Text"
Ensure-Field "Rechnungen" "Verwendungszweck" "Verwendungszweck" "Text"
Ensure-Field "Rechnungen" "Periode" "Periode" "Text"
Ensure-Field "Rechnungen" "Kategorie" "Kategorie" "Text"
Ensure-Field "Rechnungen" "BelegLink" "Beleg-Link" "URL"
Ensure-Field "Rechnungen" "DriveItemId" "DriveItem-ID" "Text"
Ensure-Field "Rechnungen" "Dateiname" "Dateiname" "Text"
Ensure-Field "Rechnungen" "ZusatzdatenJson" "Zusatzdaten JSON" "Note"
Ensure-Field "Rechnungen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Rechnungen" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Rechnungen" "Beteiligter" "Beteiligter" "Beteiligte_Kontakte"
Ensure-Lookup "Rechnungen" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Rechnungen" "Leistungsakte" "Leistungsakte" "Leistungsakten"
Ensure-Lookup "Rechnungen" "SepaLauf" "SEPA-Lauf" "SEPA_Zahlungslaeufe"

Ensure-Field "Ratenplaene" "PlanNr" "Plan-Nr." "Text"
Ensure-Field "Ratenplaene" "Glaeubiger" "Gläubiger" "Text"
Ensure-Field "Ratenplaene" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Ratenplaene" "Gesamtbetrag" "Gesamtbetrag" "Currency"
Ensure-Field "Ratenplaene" "RateBetrag" "Monatsrate" "Currency"
Ensure-Field "Ratenplaene" "AnzahlRaten" "Anzahl Raten" "Number"
Ensure-Field "Ratenplaene" "ErsteRateAm" "Erste Rate am" "DateTime"
Ensure-Field "Ratenplaene" "Status" "Status" "Text"
Ensure-Field "Ratenplaene" "RatenJson" "Raten JSON" "Note" -NumLines 10
Ensure-Field "Ratenplaene" "Notizen" "Notizen" "Note"
Ensure-Lookup "Ratenplaene" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Ratenplaene" "Rechnung" "Rechnung" "Rechnungen"

Ensure-Field "Kontoumsaetze" "Buchungsdatum" "Buchungsdatum" "DateTime"
Ensure-Field "Kontoumsaetze" "Wertstellung" "Wertstellung" "DateTime"
Ensure-Field "Kontoumsaetze" "Betrag" "Betrag" "Currency"
Ensure-Field "Kontoumsaetze" "Gegenkonto" "Gegenkonto" "Text"
Ensure-Field "Kontoumsaetze" "Iban" "IBAN" "Text"
Ensure-Field "Kontoumsaetze" "Verwendungszweck" "Verwendungszweck" "Note" -NumLines 3
Ensure-Field "Kontoumsaetze" "Fingerprint" "Fingerprint" "Text"
Ensure-Field "Kontoumsaetze" "AbgleichStatus" "Abgleich-Status" "Choice" @("Offen", "Abgeglichen (Rechnung)", "Abgeglichen (Vertrag)", "Ignoriert")
Ensure-Lookup "Kontoumsaetze" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Kontoumsaetze" "Rechnung" "Rechnung" "Rechnungen"
Ensure-Lookup "Kontoumsaetze" "Vertrag" "Vertrag" "Vertragsakten"

Ensure-Field "Bescheide" "Bescheidart" "Bescheidart" "Text"
Ensure-Field "Bescheide" "Bescheiddatum" "Bescheiddatum" "DateTime"
Ensure-Field "Bescheide" "ZugangAm" "Zugang am" "DateTime"
Ensure-Field "Bescheide" "BwzVon" "BWZ von" "DateTime"
Ensure-Field "Bescheide" "BwzBis" "BWZ bis" "DateTime"
Ensure-Field "Bescheide" "BetragMonat" "Betrag / Monat" "Currency"
Ensure-Field "Bescheide" "Vorlaeufig" "Vorläufig" "Boolean"
Ensure-Field "Bescheide" "RechtsbehelfsfristAm" "Rechtsbehelfsfrist" "DateTime"
Ensure-Field "Bescheide" "Status" "Status" "Text"
Ensure-Field "Bescheide" "MonatsbetraegeJson" "Monatsbeträge JSON" "Note"
Ensure-Field "Bescheide" "Notizen" "Notizen" "Note"
Ensure-Lookup "Bescheide" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Bescheide" "Leistungsakte" "Leistungsakte" "Leistungsakten"

Ensure-Field "Rechtsbehelfe" "RbNr" "RB-Nr." "Text"
Ensure-Field "Rechtsbehelfe" "Art" "Art" "Text"
Ensure-Field "Rechtsbehelfe" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Rechtsbehelfe" "EingereichtAm" "Eingereicht am" "DateTime"
Ensure-Field "Rechtsbehelfe" "Versandart" "Versandart" "Text"
Ensure-Field "Rechtsbehelfe" "FristEnde" "Fristende" "DateTime"
Ensure-Field "Rechtsbehelfe" "Status" "Status" "Text"
Ensure-Field "Rechtsbehelfe" "Ergebnis" "Ergebnis" "Text"
Ensure-Field "Rechtsbehelfe" "Notizen" "Notizen" "Note"
Ensure-Lookup "Rechtsbehelfe" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Rechtsbehelfe" "Leistungsakte" "Leistungsakte" "Leistungsakten"
Ensure-Lookup "Rechtsbehelfe" "Bescheid" "Bescheid" "Bescheide"

Ensure-Field "Fristen_Aufgaben" "Modul" "Modul" "Text"
Ensure-Field "Fristen_Aufgaben" "Art" "Art" "Text"
Ensure-Field "Fristen_Aufgaben" "FaelligAm" "Fällig am" "DateTime"
Ensure-Field "Fristen_Aufgaben" "Prioritaet" "Priorität" "Text"
Ensure-Field "Fristen_Aufgaben" "Status" "Status" "Text"
Ensure-Field "Fristen_Aufgaben" "BezugTyp" "Bezug-Typ" "Text"
Ensure-Field "Fristen_Aufgaben" "BezugNr" "Bezug-Nr." "Text"
Ensure-Field "Fristen_Aufgaben" "Notizen" "Notizen" "Note"
Ensure-Lookup "Fristen_Aufgaben" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Fristen_Aufgaben" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Fristen_Aufgaben" "Leistungsakte" "Leistungsakte" "Leistungsakten"
Ensure-Lookup "Fristen_Aufgaben" "Steuerakte" "Steuerakte" "Steuerakten"

Ensure-Field "Zahlungen_Forderungen" "Art" "Art" "Choice" @("Forderung", "Rückforderung", "Nachzahlung", "Auszahlung")
Ensure-Field "Zahlungen_Forderungen" "Betrag" "Betrag" "Currency"
Ensure-Field "Zahlungen_Forderungen" "FaelligAm" "Fällig am" "DateTime"
Ensure-Field "Zahlungen_Forderungen" "BezahltAm" "Bezahlt am" "DateTime"
Ensure-Field "Zahlungen_Forderungen" "Status" "Status" "Text"
Ensure-Field "Zahlungen_Forderungen" "Empfaenger" "Empfänger" "Text"
Ensure-Field "Zahlungen_Forderungen" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Zahlungen_Forderungen" "Iban" "IBAN" "Text"
Ensure-Field "Zahlungen_Forderungen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Zahlungen_Forderungen" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Zahlungen_Forderungen" "Leistungsakte" "Leistungsakte" "Leistungsakten"
Ensure-Lookup "Zahlungen_Forderungen" "UebergebenRechnung" "Übergebene Rechnung" "Rechnungen"

Ensure-Field "Schriftverkehr_Journal" "SvNr" "SV-Nr." "Text"
Ensure-Field "Schriftverkehr_Journal" "Datum" "Datum" "DateTime"
Ensure-Field "Schriftverkehr_Journal" "Richtung" "Richtung" "Choice" @("Ausgehend", "Eingehend", "Intern / Notiz")
Ensure-Field "Schriftverkehr_Journal" "Kanal" "Kanal" "Text"
Ensure-Field "Schriftverkehr_Journal" "Partner" "Partner" "Text"
Ensure-Field "Schriftverkehr_Journal" "EmpfaengerEmail" "Empfänger E-Mail" "Text"
Ensure-Field "Schriftverkehr_Journal" "EmpfaengerFax" "Empfänger Fax" "Text"
Ensure-Field "Schriftverkehr_Journal" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Schriftverkehr_Journal" "Status" "Status" "Text"
Ensure-Field "Schriftverkehr_Journal" "DateiLink" "Datei-Link" "URL"
Ensure-Field "Schriftverkehr_Journal" "VersandnachweisLink" "Versandnachweis-Link" "URL"
Ensure-Field "Schriftverkehr_Journal" "VersandnachweisName" "Versandnachweis-Name" "Text"
Ensure-Field "Schriftverkehr_Journal" "Inhalt" "Inhalt" "Note" -NumLines 8
Ensure-Lookup "Schriftverkehr_Journal" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Schriftverkehr_Journal" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Schriftverkehr_Journal" "Leistungsakte" "Leistungsakte" "Leistungsakten"
Ensure-Lookup "Schriftverkehr_Journal" "Steuerakte" "Steuerakte" "Steuerakten"

Ensure-Field "Protokoll_Audit" "Zeitpunkt" "Zeitpunkt" "Text"
Ensure-Field "Protokoll_Audit" "Modul" "Modul" "Text"
Ensure-Field "Protokoll_Audit" "Aktion" "Aktion" "Text"
Ensure-Field "Protokoll_Audit" "ObjektTyp" "Objekttyp" "Text"
Ensure-Field "Protokoll_Audit" "ObjektNr" "Objekt-Nr." "Text"
Ensure-Field "Protokoll_Audit" "Benutzer" "Benutzer" "Text"
Ensure-Field "Protokoll_Audit" "Details" "Details" "Note"
Ensure-Lookup "Protokoll_Audit" "Person" "Person" "Personen_Haushalte"

# 4. Optionale Dokument-Metadaten auf Bibliothek "Ablage"
Ensure-Field "Ablage" "Kategorie" "Kategorie" "Text"
Ensure-Field "Ablage" "Dokumentart" "Dokumentart" "Text"
Ensure-Field "Ablage" "Dokumentdatum" "Dokumentdatum" "DateTime"
Ensure-Field "Ablage" "Betrag" "Betrag" "Currency"
Ensure-Field "Ablage" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Ablage" "VZ" "Veranlagungszeitraum" "Text"
Ensure-Field "Ablage" "Notizen" "Notizen" "Note"
Ensure-Lookup "Ablage" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Ablage" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Ablage" "Leistungsakte" "Leistungsakte" "Leistungsakten"

# 4b. Optionale Erweiterungslisten (100% Fachabdeckung InvoiceDesk-main.zip: 70 + 40 Modelle)
Ensure-Field "Kontoumsaetze" "ImportBatch" "Import-Batch" "Text"

$extLists = @(
    "Lohnabrechnungen", "Abwesenheiten", "Kredite", "Versicherungen_Schaeden",
    "Gesundheit", "Zaehler", "Nebenkostenabrechnungen", "Inventar",
    "Budgets_Kostenstellen", "BG_Mitglieder", "Checkliste_Mitwirkung",
    "Anhoerungen_Sanktionen", "Steuer_Vorgaenge"
)
foreach ($el in $extLists) { Ensure-List $el | Out-Null }

# Lohnabrechnungen (29 DATEV-Kernfelder)
Ensure-Field "Lohnabrechnungen" "Monat" "Monat (YYYY-MM)" "Text"
Ensure-Field "Lohnabrechnungen" "Art" "Art" "Text"
Ensure-Field "Lohnabrechnungen" "KorrekturModus" "Korrekturmodus" "Choice" @("normal", "differenz", "ersetzend")
Ensure-Field "Lohnabrechnungen" "Arbeitgeber" "Arbeitgeber" "Text"
Ensure-Field "Lohnabrechnungen" "AusgezahltAm" "Ausgezahlt am" "DateTime"
foreach ($c in @("Gesamtbrutto", "Steuerbrutto", "SvBrutto", "Lohnsteuer", "Soli", "Kirchensteuer", "KvAn", "PvAn", "RvAn", "AvAn", "Nettoverdienst", "SonstigeAbzuege", "Auszahlungsbetrag")) {
    Ensure-Field "Lohnabrechnungen" $c $c "Currency"
}
Ensure-Field "Lohnabrechnungen" "GleitzeitSaldo" "Gleitzeitsaldo (Std.)" "Number"
Ensure-Field "Lohnabrechnungen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Lohnabrechnungen" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Lohnabrechnungen" "Vertrag" "Vertragsakte" "Vertragsakten"

# Abwesenheiten
Ensure-Field "Abwesenheiten" "Art" "Art" "Text"
Ensure-Field "Abwesenheiten" "Status" "Status" "Text"
Ensure-Field "Abwesenheiten" "Von" "Von" "DateTime"
Ensure-Field "Abwesenheiten" "Bis" "Bis" "DateTime"
Ensure-Field "Abwesenheiten" "Tage" "Tage" "Number"
Ensure-Field "Abwesenheiten" "Attest" "Attest" "Text"
Ensure-Field "Abwesenheiten" "Notizen" "Notizen" "Note"
Ensure-Lookup "Abwesenheiten" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Abwesenheiten" "Vertrag" "Vertragsakte" "Vertragsakten"

# Kredite & Darlehen
Ensure-Field "Kredite" "Art" "Art" "Text"
Ensure-Field "Kredite" "Glaeubiger" "Gläubiger" "Text"
Ensure-Field "Kredite" "Vertragsnummer" "Vertragsnummer" "Text"
Ensure-Field "Kredite" "Urspruenglich" "Ursprungsbetrag" "Currency"
Ensure-Field "Kredite" "Restschuld" "Restschuld" "Currency"
Ensure-Field "Kredite" "Zinssatz" "Zinssatz (%)" "Number"
Ensure-Field "Kredite" "Monatsrate" "Monatsrate" "Currency"
Ensure-Field "Kredite" "Beginn" "Beginn" "DateTime"
Ensure-Field "Kredite" "ZinsbindungBis" "Zinsbindung bis" "DateTime"
Ensure-Field "Kredite" "Status" "Status" "Text"
Ensure-Field "Kredite" "SondertilgungenJson" "Sondertilgungen JSON" "Note"
Ensure-Field "Kredite" "Notizen" "Notizen" "Note"
Ensure-Lookup "Kredite" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Kredite" "Vertrag" "Vertragsakte" "Vertragsakten"

# Versicherungen_Schaeden
Ensure-Field "Versicherungen_Schaeden" "SchadensNr" "Schadens-Nr." "Text"
Ensure-Field "Versicherungen_Schaeden" "Art" "Art" "Text"
Ensure-Field "Versicherungen_Schaeden" "Status" "Status" "Text"
Ensure-Field "Versicherungen_Schaeden" "Versicherer" "Versicherer" "Text"
Ensure-Field "Versicherungen_Schaeden" "Aktenzeichen" "Aktenzeichen" "Text"
Ensure-Field "Versicherungen_Schaeden" "Schadensdatum" "Schadensdatum" "DateTime"
Ensure-Field "Versicherungen_Schaeden" "EingereichtAm" "Eingereicht am" "DateTime"
Ensure-Field "Versicherungen_Schaeden" "Gefordert" "Gefordert" "Currency"
Ensure-Field "Versicherungen_Schaeden" "Bewilligt" "Bewilligt" "Currency"
Ensure-Field "Versicherungen_Schaeden" "Ausgezahlt" "Ausgezahlt" "Currency"
Ensure-Field "Versicherungen_Schaeden" "Selbstbeteiligung" "Selbstbeteiligung" "Currency"
Ensure-Field "Versicherungen_Schaeden" "Notizen" "Notizen" "Note"
Ensure-Lookup "Versicherungen_Schaeden" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Versicherungen_Schaeden" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Versicherungen_Schaeden" "Rechnung" "Rechnung" "Rechnungen"

# Gesundheit
Ensure-Field "Gesundheit" "Art" "Art" "Text"
Ensure-Field "Gesundheit" "Arzt" "Arzt / Einrichtung" "Text"
Ensure-Field "Gesundheit" "Fachrichtung" "Fachrichtung" "Text"
Ensure-Field "Gesundheit" "Datum" "Datum" "DateTime"
Ensure-Field "Gesundheit" "GueltigBis" "Gültig bis" "DateTime"
Ensure-Field "Gesundheit" "Wiedervorlage" "Wiedervorlage" "DateTime"
Ensure-Field "Gesundheit" "Diagnose" "Diagnose" "Text"
Ensure-Field "Gesundheit" "ICD" "ICD-Code" "Text"
Ensure-Field "Gesundheit" "Kosten" "Kosten" "Currency"
Ensure-Field "Gesundheit" "Zuzahlung" "Zuzahlung" "Currency"
Ensure-Field "Gesundheit" "Notizen" "Notizen" "Note"
Ensure-Lookup "Gesundheit" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Gesundheit" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Gesundheit" "Rechnung" "Rechnung" "Rechnungen"

# Zaehler & Nebenkostenabrechnungen
Ensure-Field "Zaehler" "Zaehlernummer" "Zählernummer" "Text"
Ensure-Field "Zaehler" "Medium" "Medium" "Text"
Ensure-Field "Zaehler" "Einheit" "Einheit" "Text"
Ensure-Field "Zaehler" "Raum" "Raum" "Text"
Ensure-Field "Zaehler" "Arbeitspreis" "Arbeitspreis" "Currency"
Ensure-Field "Zaehler" "GrundpreisMonat" "Grundpreis / Monat" "Currency"
Ensure-Field "Zaehler" "Abschlag" "Abschlag" "Currency"
Ensure-Field "Zaehler" "AblesungenJson" "Ablesungen JSON" "Note"
Ensure-Field "Zaehler" "Notizen" "Notizen" "Note"
Ensure-Lookup "Zaehler" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Zaehler" "Vertrag" "Vertragsakte" "Vertragsakten"

Ensure-Field "Nebenkostenabrechnungen" "ZeitraumVon" "Zeitraum von" "DateTime"
Ensure-Field "Nebenkostenabrechnungen" "ZeitraumBis" "Zeitraum bis" "DateTime"
Ensure-Field "Nebenkostenabrechnungen" "Wohnflaeche" "Wohnfläche (m²)" "Number"
Ensure-Field "Nebenkostenabrechnungen" "Gesamtkosten" "Gesamtkosten" "Currency"
Ensure-Field "Nebenkostenabrechnungen" "Vorauszahlungen" "Vorauszahlungen" "Currency"
Ensure-Field "Nebenkostenabrechnungen" "Ergebnis" "Ergebnis" "Currency"
Ensure-Field "Nebenkostenabrechnungen" "NeuerAbschlag" "Neuer Abschlag" "Currency"
Ensure-Field "Nebenkostenabrechnungen" "Status" "Status" "Text"
Ensure-Field "Nebenkostenabrechnungen" "PositionenJson" "Positionen JSON" "Note"
Ensure-Field "Nebenkostenabrechnungen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Nebenkostenabrechnungen" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Nebenkostenabrechnungen" "Vertrag" "Vertragsakte" "Vertragsakten"

# Inventar & Budgets_Kostenstellen
Ensure-Field "Inventar" "InventarNr" "Inventar-Nr." "Text"
Ensure-Field "Inventar" "Kategorie" "Kategorie" "Text"
Ensure-Field "Inventar" "Standort" "Standort" "Text"
Ensure-Field "Inventar" "Hersteller" "Hersteller" "Text"
Ensure-Field "Inventar" "Modell" "Modell" "Text"
Ensure-Field "Inventar" "Seriennummer" "Seriennummer" "Text"
Ensure-Field "Inventar" "Kaufdatum" "Kaufdatum" "DateTime"
Ensure-Field "Inventar" "Kaufpreis" "Kaufpreis" "Currency"
Ensure-Field "Inventar" "GarantieBis" "Garantie bis" "DateTime"
Ensure-Field "Inventar" "Wiederbeschaffung" "Wiederbeschaffung" "Currency"
Ensure-Field "Inventar" "Status" "Status" "Text"
Ensure-Field "Inventar" "Notizen" "Notizen" "Note"
Ensure-Lookup "Inventar" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Inventar" "Vertrag" "Vertragsakte" "Vertragsakten"
Ensure-Lookup "Inventar" "Rechnung" "Rechnung" "Rechnungen"

Ensure-Field "Budgets_Kostenstellen" "Typ" "Typ" "Text"
Ensure-Field "Budgets_Kostenstellen" "Jahr" "Jahr" "Number"
Ensure-Field "Budgets_Kostenstellen" "Monat" "Monat" "Number"
Ensure-Field "Budgets_Kostenstellen" "Kostenstelle" "Kostenstelle" "Text"
Ensure-Field "Budgets_Kostenstellen" "Kategorie" "Kategorie" "Text"
Ensure-Field "Budgets_Kostenstellen" "SollBetrag" "Soll-Betrag" "Currency"
Ensure-Field "Budgets_Kostenstellen" "IstBetrag" "Ist-Betrag" "Currency"
Ensure-Field "Budgets_Kostenstellen" "Intervall" "Intervall" "Text"
Ensure-Field "Budgets_Kostenstellen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Budgets_Kostenstellen" "Person" "Person" "Personen_Haushalte"

# Leistungsakten-Zusatzlisten: BG_Mitglieder, Checkliste_Mitwirkung, Anhoerungen_Sanktionen
Ensure-Field "BG_Mitglieder" "Rolle" "Rolle" "Text"
Ensure-Field "BG_Mitglieder" "Geburtsdatum" "Geburtsdatum" "DateTime"
Ensure-Field "BG_Mitglieder" "Eintritt" "Eintritt" "DateTime"
Ensure-Field "BG_Mitglieder" "Austritt" "Austritt" "DateTime"
Ensure-Field "BG_Mitglieder" "Brutto" "Brutto" "Currency"
Ensure-Field "BG_Mitglieder" "Netto" "Netto" "Currency"
Ensure-Field "BG_Mitglieder" "SonstEinkommen" "Sonstiges Einkommen" "Currency"
Ensure-Field "BG_Mitglieder" "Mehrbedarf" "Mehrbedarf" "Currency"
Ensure-Field "BG_Mitglieder" "Kindergeld" "Kindergeld" "Text"
Ensure-Field "BG_Mitglieder" "Notizen" "Notizen" "Note"
Ensure-Lookup "BG_Mitglieder" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "BG_Mitglieder" "Leistungsakte" "Leistungsakte" "Leistungsakten"

Ensure-Field "Checkliste_Mitwirkung" "Gruppe" "Gruppe" "Text"
Ensure-Field "Checkliste_Mitwirkung" "Pflicht" "Pflicht" "Text"
Ensure-Field "Checkliste_Mitwirkung" "Status" "Status" "Text"
Ensure-Field "Checkliste_Mitwirkung" "EingereichtAm" "Eingereicht am" "DateTime"
Ensure-Field "Checkliste_Mitwirkung" "Notizen" "Notizen" "Note"
Ensure-Lookup "Checkliste_Mitwirkung" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Checkliste_Mitwirkung" "Leistungsakte" "Leistungsakte" "Leistungsakten"

Ensure-Field "Anhoerungen_Sanktionen" "Typ" "Typ" "Text"
Ensure-Field "Anhoerungen_Sanktionen" "Status" "Status" "Text"
Ensure-Field "Anhoerungen_Sanktionen" "Datum" "Datum" "DateTime"
Ensure-Field "Anhoerungen_Sanktionen" "FristBis" "Frist bis" "DateTime"
Ensure-Field "Anhoerungen_Sanktionen" "Prozent" "Prozent" "Number"
Ensure-Field "Anhoerungen_Sanktionen" "Betrag" "Betrag" "Currency"
Ensure-Field "Anhoerungen_Sanktionen" "Notizen" "Notizen" "Note"
Ensure-Lookup "Anhoerungen_Sanktionen" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Anhoerungen_Sanktionen" "Leistungsakte" "Leistungsakte" "Leistungsakten"

# Steuer_Vorgaenge (TaxStep / TaxItem / TaxSlip ELSTER)
Ensure-Field "Steuer_Vorgaenge" "Typ" "Typ" "Text"
Ensure-Field "Steuer_Vorgaenge" "VZ" "Veranlagungszeitraum" "Text"
Ensure-Field "Steuer_Vorgaenge" "Bereich" "Bereich" "Text"
Ensure-Field "Steuer_Vorgaenge" "Datum" "Datum" "DateTime"
Ensure-Field "Steuer_Vorgaenge" "Betrag" "Betrag" "Currency"
Ensure-Field "Steuer_Vorgaenge" "Quelle" "Quelle" "Text"
Ensure-Field "Steuer_Vorgaenge" "Status" "Status" "Text"
Ensure-Field "Steuer_Vorgaenge" "DetailsJson" "Details JSON" "Note"
Ensure-Field "Steuer_Vorgaenge" "Notizen" "Notizen" "Note"
Ensure-Lookup "Steuer_Vorgaenge" "Person" "Person" "Personen_Haushalte"
Ensure-Lookup "Steuer_Vorgaenge" "Steuerakte" "Steuerakte" "Steuerakten"

# 5. Startseite anlegen (falls nicht vorhanden)
$page = Get-PnPPage -Identity "Startseite.aspx" -ErrorAction SilentlyContinue
if (-not $page) {
    Add-PnPPage -Name "Startseite" -LayoutType Home -Title "InvoiceDesk & Leistungsakten" -Publish | Out-Null
    Write-Host "[+] Startseite.aspx erstellt und veröffentlicht" -ForegroundColor Green
}

Write-Host "`n[OK] Provisionierung für InvoiceDesk & Leistungsakten abgeschlossen." -ForegroundColor Green
