import React, { useEffect, useState } from "react";
import { api, fmtDate, openAkteFenster } from "./api";
import { Kpi, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

/**
 * Universelle Elektronische Akte (eAkte) im rechten Split-Bereich jedes Aktenfensters:
 * - Modulspezifische Registerblätter (01..06) + Gesamtansicht
 * - Drag-&-Drop Multi-Beleg-Upload (mit unverändertem Originaldateinamen)
 * - Chronologische Blatt-Paginierung (Bl. 001, Bl. 002, …)
 * - Direkt eingebetteter PDF-/Belegleser zum parallelen Abtippen & Prüfen
 * - Aktenvermerke / Telefonnotizen / Verfügungen direkt zur Akte heften
 */
export function EAkteSplitPanel({
  modul,
  recordId,
  stagedFiles,
  onStageFiles,
  toast,
}: {
  modul: string;
  recordId: number | "neu";
  stagedFiles?: File[];
  onStageFiles?: (files: File[]) => void;
  toast: ToastFn;
}) {
  const [data, setData] = useState<any>(null);
  const [activeReg, setActiveReg] = useState<string>("ALLE");
  const [uploadReg, setUploadReg] = useState<string>("");
  const [dokArt, setDokArt] = useState<string>("Originalbeleg");
  const [tab, setTab] = useState<"blaetter" | "vermerke">("blaetter");
  const [selBlatt, setSelBlatt] = useState<any>(null);
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [showVermerk, setShowVermerk] = useState(false);
  const [vermerkTitel, setVermerkTitel] = useState("");
  const [vermerkKanal, setVermerkKanal] = useState("Aktenvermerk");
  const [vermerkText, setVermerkText] = useState("");

  const load = () => {
    if (recordId === "neu") return;
    api.eakteDetail(modul, Number(recordId)).then((res) => {
      setData(res);
      if (!uploadReg && res.registerKatalog?.[0]) setUploadReg(res.registerKatalog[0]);
      if (res.blaetter?.length && (!selBlatt || !res.blaetter.some((b: any) => b.driveItemId === selBlatt.driveItemId))) {
        setSelBlatt(res.blaetter[0]);
      } else if (!res.blaetter?.length) {
        setSelBlatt(null);
      }
    }).catch((e) => toast(`eAkte: ${e.message}`, "err"));
  };

  useEffect(() => {
    setSelBlatt(null);
    setActiveReg("ALLE");
    load();
  }, [modul, recordId]);

  const handleFiles = async (fl: FileList | File[] | null) => {
    if (!fl || !fl.length) return;
    const arr = Array.from(fl);
    if (recordId === "neu") {
      if (onStageFiles) {
        onStageFiles([...(stagedFiles || []), ...arr]);
        toast(`${arr.length} Dokument(e) für eAkte vorgemerkt – werden beim Speichern hochgeladen`, "info");
      }
      return;
    }
    setUploading(true);
    try {
      await api.eakteUpload(modul, Number(recordId), arr, {
        register: uploadReg || data?.registerKatalog?.[0] || "",
        dokumentart: dokArt,
        datum: new Date().toISOString().slice(0, 10),
      });
      toast(`${arr.length} Dokument(e) zur eAkte genommen`, "ok");
      load();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setUploading(false);
    }
  };

  if (recordId === "neu") {
    return (
      <div style={{ padding: 16 }}>
        <div className="eakte-head" style={{ margin: "-16px -16px 14px" }}>
          <strong>📁 Elektronische Akte (Neuanlage)</strong>
          <Pill label={`${stagedFiles?.length || 0} vorgemerkt`} tone="info" />
        </div>
        <div
          className={`eakte-dropzone ${drag ? "drag" : ""}`}
          style={{ margin: 0, padding: 22, flexDirection: "column", textAlign: "center" }}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files); }}
        >
          <div style={{ fontWeight: 700, fontSize: 13.5 }}>PDFs, Scans oder Schreiben hier hineinziehen</div>
          <div className="muted">Die Dateien werden beim Klick auf „Speichern“ automatisch mit Original-Dateinamen in die neue eAkte abgelegt.</div>
          <label className="btn btn-sm btn-primary" style={{ marginTop: 8 }}>
            Dateien auswählen …
            <input type="file" multiple hidden onChange={(e) => handleFiles(e.target.files)} />
          </label>
        </div>
        {!!stagedFiles?.length && (
          <div style={{ marginTop: 12 }}>
            <div className="muted" style={{ fontSize: 11.5, marginBottom: 6 }}>Vorgemerkte Aktenblätter:</div>
            {stagedFiles.map((f, idx) => (
              <div key={idx} style={{ display: "flex", justifyContent: "space-between", padding: "6px 8px", background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 4, marginBottom: 4, fontSize: 12.5 }}>
                <span className="truncate">Bl. 00{idx + 1} · {f.name}</span>
                {onStageFiles && (
                  <button type="button" className="btn-link" onClick={() => onStageFiles(stagedFiles.filter((_, i) => i !== idx))}>Entfernen</button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  const regs: string[] = data?.registerKatalog || [];
  const allBlaetter: any[] = data?.blaetter || [];
  const filteredBlaetter = activeReg === "ALLE" ? allBlaetter : allBlaetter.filter((b) => b.register === activeReg);
  const vermerke: any[] = data?.vermerke || [];

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <div className="eakte-head">
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 700, fontSize: 13.2 }} className="truncate">
            📁 {data?.akteTypLabel || "eAkte"} · <span className="mono">{data?.aktenNr || `#${recordId}`}</span>
          </div>
          <div className="muted truncate" style={{ fontSize: 11 }} title={data?.ordnerPfad}>
            SharePoint-Pfad: /{data?.ordnerPfad || "…"}
          </div>
        </div>
        <div className="toolbar" style={{ flexShrink: 0 }}>
          <button type="button" className={`btn btn-sm ${tab === "blaetter" ? "btn-primary" : ""}`} onClick={() => setTab("blaetter")}>
            Blätter ({allBlaetter.length})
          </button>
          <button type="button" className={`btn btn-sm ${tab === "vermerke" ? "btn-primary" : ""}`} onClick={() => setTab("vermerke")}>
            Vermerke ({vermerke.length})
          </button>
          {data?.ordnerUrl && (
            <a className="btn btn-sm" href={data.ordnerUrl} target="_blank" rel="noreferrer" title="SharePoint-Aktenordner öffnen">↗</a>
          )}
        </div>
      </div>

      {tab === "blaetter" ? (
        <>
          <div className="eakte-reg-bar">
            <button type="button" className={`eakte-reg-chip ${activeReg === "ALLE" ? "active" : ""}`} onClick={() => setActiveReg("ALLE")}>
              Alle ({allBlaetter.length})
            </button>
            {regs.map((r) => {
              const cnt = allBlaetter.filter((b) => b.register === r).length;
              return (
                <button key={r} type="button" className={`eakte-reg-chip ${activeReg === r ? "active" : ""}`} onClick={() => { setActiveReg(r); setUploadReg(r); }}>
                  {r} {cnt > 0 ? `(${cnt})` : ""}
                </button>
              );
            })}
          </div>

          <div
            className={`eakte-dropzone ${drag ? "drag" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files); }}
          >
            <div style={{ display: "flex", gap: 6, alignItems: "center", flex: 1, minWidth: 180 }}>
              <select className="select" style={{ minHeight: 28, padding: "2px 6px", fontSize: 11.8 }} value={uploadReg} onChange={(e) => setUploadReg(e.target.value)}>
                {regs.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
              <select className="select" style={{ minHeight: 28, padding: "2px 6px", fontSize: 11.8, maxWidth: 135 }} value={dokArt} onChange={(e) => setDokArt(e.target.value)}>
                {["Originalbeleg", "Vertrag / Police", "Bescheid", "Abrechnung", "Nachweis", "Schreiben / Sendebericht", "Foto"].map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            </div>
            <label className="btn btn-sm btn-primary" style={{ cursor: "pointer" }}>
              {uploading ? "Lädt hoch …" : "+ Zur eAkte heften"}
              <input type="file" multiple hidden disabled={uploading} onChange={(e) => handleFiles(e.target.files)} />
            </label>
          </div>

          <div className="eakte-list">
            {filteredBlaetter.length === 0 ? (
              <div className="muted" style={{ padding: 16, textAlign: "center", fontSize: 12.5 }}>
                Noch keine Aktenblätter in diesem Register — Dateien einfach oben hineinziehen.
              </div>
            ) : (
              <table className="tbl" style={{ fontSize: 12 }}>
                <thead>
                  <tr><th>Blatt</th><th>Dokument (Originalname)</th><th>Register</th><th>Datum</th><th /></tr>
                </thead>
                <tbody>
                  {filteredBlaetter.map((b) => (
                    <tr key={b.driveItemId || b.name} className={`clickable ${selBlatt?.driveItemId === b.driveItemId ? "selected" : ""}`} onClick={() => setSelBlatt(b)}>
                      <td className="mono" style={{ fontWeight: 700, whiteSpace: "nowrap" }}>{b.blattNr}</td>
                      <td className="truncate" style={{ maxWidth: 190, fontWeight: 600 }} title={b.name}>{b.name}</td>
                      <td className="truncate" style={{ maxWidth: 120 }} title={b.register}><span className="muted">{b.register.slice(0, 18)}</span></td>
                      <td style={{ whiteSpace: "nowrap" }}>{fmtDate(b.datum)}</td>
                      <td className="num">
                        {b.driveItemId && (
                          <button
                            type="button"
                            className="btn-link"
                            style={{ color: "#991b1b", fontSize: 11 }}
                            title="Blatt aus eAkte entfernen"
                            onClick={async (e) => {
                              e.stopPropagation();
                              try {
                                await api.eakteDeleteDatei(b.driveItemId);
                                toast("Blatt aus eAkte entfernt", "info");
                                load();
                              } catch (err: any) { toast(err.message, "err"); }
                            }}
                          >✕</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div className="eakte-viewer">
            {selBlatt ? (
              <>
                <div style={{ padding: "5px 10px", background: "#1e293b", color: "#f8fafc", fontSize: 11.5, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="truncate"><strong>{selBlatt.blattNr}</strong> · {selBlatt.name} ({selBlatt.dokumentart})</span>
                  <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
                    {selBlatt.downloadUrl && <a href={selBlatt.downloadUrl} style={{ color: "#93c5fd" }}>Download</a>}
                    {selBlatt.webUrl && selBlatt.webUrl !== "#" && <a href={selBlatt.webUrl} target="_blank" rel="noreferrer" style={{ color: "#93c5fd" }}>SharePoint ↗</a>}
                  </div>
                </div>
                <iframe title={selBlatt.name} src={selBlatt.streamUrl} />
              </>
            ) : (
              <div className="muted" style={{ margin: "auto", padding: 20, textAlign: "center", fontSize: 12.5 }}>
                Aktenblatt auswählen oder PDF hochladen, um den Beleg hier direkt neben der Eingabemaske zu lesen.
              </div>
            )}
          </div>
        </>
      ) : (
        <div style={{ flex: 1, overflowY: "auto", padding: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <strong style={{ fontSize: 12.5 }}>Aktenvermerke, Verfügungen &amp; Schriftverkehr</strong>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => setShowVermerk((v) => !v)}>
              {showVermerk ? "Schließen" : "+ Neuer Aktenvermerk"}
            </button>
          </div>
          {showVermerk && (
            <div className="card" style={{ padding: 12, marginBottom: 12, background: "#f8fafc" }}>
              <div className="fg-12">
                <div className="field c-8"><label>Betreff / Stichwort</label><input className="input" value={vermerkTitel} onChange={(e) => setVermerkTitel(e.target.value)} placeholder="z. B. Telefonat mit Sachbearbeitung wg. Rückfrage" /></div>
                <div className="field c-4"><label>Art</label>
                  <select className="select" value={vermerkKanal} onChange={(e) => setVermerkKanal(e.target.value)}>
                    {["Aktenvermerk", "Telefonnotiz", "Prüfverfügung", "E-Mail-Notiz", "Behördenkontakt"].map((k) => <option key={k} value={k}>{k}</option>)}
                  </select>
                </div>
                <div className="field c-12"><label>Inhalt des Vermerks</label><textarea className="textarea" value={vermerkText} onChange={(e) => setVermerkText(e.target.value)} placeholder="Gesprächsinhalt, Zusagen, Name des Gesprächspartners, Frist …" /></div>
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 8 }}>
                <button type="button" className="btn btn-sm btn-primary" onClick={async () => {
                  if (!vermerkTitel.trim() && !vermerkText.trim()) return;
                  try {
                    await api.eakteVermerk(modul, Number(recordId), { titel: vermerkTitel || vermerkKanal, kanal: vermerkKanal, inhalt: vermerkText });
                    setVermerkTitel(""); setVermerkText(""); setShowVermerk(false);
                    toast("Aktenvermerk revisionssicher zur eAkte genommen", "ok");
                    load();
                  } catch (e: any) { toast(e.message, "err"); }
                }}>Zur eAkte heften</button>
              </div>
            </div>
          )}
          {vermerke.length === 0 ? (
            <div className="muted" style={{ padding: 16, textAlign: "center" }}>Noch keine Aktenvermerke oder Schreiben zu dieser Akte vorhanden.</div>
          ) : vermerke.map((v) => (
            <div key={v.id} className="card" style={{ padding: 10, marginBottom: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                <span className="mono" style={{ fontWeight: 700 }}>{v.svNr} · {v.kanal}</span>
                <span className="muted">{fmtDate(v.datum)}</span>
              </div>
              <div style={{ fontWeight: 700, margin: "3px 0" }}>{v.titel}</div>
              {v.inhalt && <div style={{ fontSize: 12.2, whiteSpace: "pre-wrap", color: "#334155" }}>{v.inhalt}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Zentraler eAkten-Schrank (DMS-Übersicht in der Hauptnavigation):
 * Zeigt sämtliche elektronischen Akten des Haushalts strukturiert nach Aktenbereichen
 * mit Blattzähler, Volltextsuche, Vorschau und 1-Klick-Öffnen im eigenen Aktenfenster.
 */
export function EAktenSchrankView({ personId, toast }: { personId: number; toast: ToastFn }) {
  const [baum, setBaum] = useState<any>(null);
  const [search, setSearch] = useState("");
  const [activeGroup, setActiveGroup] = useState<string>("ALLE");

  const load = () => api.eakteBaum(personId).then(setBaum).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  const gruppen: any[] = baum?.gruppen || [];
  const q = search.trim().toLowerCase();

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Elektronischer Aktenschrank (eAkten-DMS)</h1>
          <p className="page-sub">Zentrale Aktenführung über Verträge, Policen, Personal/Lohn, Schäden, Gesundheit, Nebenkosten, PROSOZ-Fallakten &amp; AO/EStG-Steuerakten</p>
        </div>
        <div className="toolbar">
          <input className="input" style={{ width: 280 }} placeholder="Aktenzeichen, Titel oder Pfad suchen …" value={search} onChange={(e) => setSearch(e.target.value)} />
          <button className="btn" onClick={load}>Aktualisieren</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Geführte eAkten gesamt" value={String(baum?.gesamtAkten ?? 0)} hint="Alle Fachbereiche" />
        <Kpi label="Paginierte Aktenblätter" value={String(baum?.gesamtBlaetter ?? 0)} hint="Revisionssicher in SharePoint Ablage" tone="ok" />
        <Kpi label="Aktenbereiche" value={String(gruppen.length)} hint="Strukturierter Aktenplan (01–06)" />
      </div>

      <div className="tabs">
        <button className={`tab ${activeGroup === "ALLE" ? "active" : ""}`} onClick={() => setActiveGroup("ALLE")}>
          Alle Aktenbereiche ({baum?.gesamtAkten ?? 0})
        </button>
        {gruppen.map((g) => (
          <button key={g.modul} className={`tab ${activeGroup === g.modul ? "active" : ""}`} onClick={() => setActiveGroup(g.modul)}>
            {g.gruppe} <span className="tab-badge">{g.aktenAnzahl}</span>
          </button>
        ))}
      </div>

      {gruppen
        .filter((g) => activeGroup === "ALLE" || g.modul === activeGroup)
        .map((g) => {
          const rows = (g.akten || []).filter((a: any) => !q || `${a.aktenNr} ${a.titel} ${a.ordnerPfad}`.toLowerCase().includes(q));
          if (!rows.length && q) return null;
          return (
            <div className="card" key={g.modul}>
              <div className="card-head">
                <h3 className="card-title">📁 {g.gruppe}</h3>
                <span className="muted" style={{ fontSize: 12 }}>{g.aktenAnzahl} Akte(n) · {g.blaetterAnzahl} Aktenblätter</span>
              </div>
              <div className="table-wrap">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th style={{ width: 140 }}>Aktenzeichen</th>
                      <th>Aktenbezeichnung</th>
                      <th>eAkten-Pfad (SharePoint DMS)</th>
                      <th>Status</th>
                      <th className="num">Umfang</th>
                      <th>Letztes Blatt</th>
                      <th className="num">Aktion</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.length === 0 ? (
                      <tr><td colSpan={7} className="muted">Noch keine Akten in diesem Bereich angelegt.</td></tr>
                    ) : rows.map((a: any) => (
                      <tr key={`${a.modul}-${a.recordId}`} className="clickable" onDoubleClick={() => openAkteFenster(a.modul, a.recordId)}>
                        <td className="mono" style={{ fontWeight: 700 }}>{a.aktenNr}</td>
                        <td style={{ fontWeight: 600 }}>{a.titel}</td>
                        <td className="mono muted" style={{ fontSize: 11.5 }}>/{a.ordnerPfad}</td>
                        <td><Pill label={a.status} /></td>
                        <td className="num"><Pill label={`${a.anzahlBlaetter} Bl.`} tone={a.anzahlBlaetter > 0 ? "info" : "neutral"} /></td>
                        <td>{fmtDate(a.letztesBlattAm)}</td>
                        <td className="num">
                          <button type="button" className="btn btn-sm btn-win" onClick={() => openAkteFenster(a.modul, a.recordId)}>
                            eAkte &amp; Maske öffnen ↗
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
    </div>
  );
}
