// Web version only: a "Download for Mac" button that fetches the newest disk image for the visitor's Mac.
// Chrome and Edge can tell Apple silicon from Intel; Safari and Firefox can't, so we default to Apple silicon
// (every Mac Apple has sold since 2023) and offer Intel one click away.
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Icon } from "./components";

type Arch = "arm64" | "x64";
type Info = { version: string | null; page: string; files: Partial<Record<Arch, { url: string; size: number | null; name: string }>> };

const LABEL: Record<Arch, string> = { arm64: "Apple silicon", x64: "Intel" };
const isMac = () => /Mac/.test(navigator.userAgent) && (navigator.maxTouchPoints ?? 0) <= 1; // iPads also say "Mac"

async function detectArch(): Promise<{ arch: Arch; sure: boolean }> {
  try {
    const ua = (navigator as unknown as { userAgentData?: { getHighEntropyValues: (h: string[]) => Promise<{ architecture?: string }> } }).userAgentData;
    const v = await ua?.getHighEntropyValues(["architecture"]);
    if (v?.architecture === "arm") return { arch: "arm64", sure: true };
    if (v?.architecture === "x86") return { arch: "x64", sure: true };
  } catch {
    /* not available in this browser */
  }
  return { arch: "arm64", sure: false };
}

export const downloadHref = (arch: Arch) => `/download/mac/${arch}`;

export function useMacDownload() {
  const [info, setInfo] = useState<Info | null>(null);
  const [arch, setArch] = useState<{ arch: Arch; sure: boolean }>({ arch: "arm64", sure: false });
  useEffect(() => {
    api<Info>("/api/download/mac").then(setInfo).catch(() => {});
    detectArch().then(setArch);
  }, []);
  return { info, ...arch, mac: isMac() };
}

const mb = (n: number | null | undefined) => (n ? `${Math.round(n / 1048576)} MB` : "");

export function MacDownload() {
  const { info, arch, sure, mac } = useMacDownload();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const version = info?.version ? `v${info.version}` : "";

  return (
    <div className="mac-dl" ref={box}>
      {mac ? (
        <a className="mac-dl-main" href={downloadHref(arch)} title={`EarningsPulse ${version} for ${LABEL[arch]} Macs`}>
          <Icon name="download" size={15} /> <span>Download for Mac</span>
          <small>{LABEL[arch]}{version ? ` · ${version}` : ""}</small>
        </a>
      ) : (
        <button className="mac-dl-main" onClick={() => setOpen(!open)}>
          <Icon name="download" size={15} /> <span>Get the Mac app</span>
        </button>
      )}
      <button className="mac-dl-more" aria-label="Other downloads" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chevron" size={14} />
      </button>
      {open && (
        <div className="mac-dl-menu" role="menu">
          <b>EarningsPulse {version} for Mac</b>
          <span className="muted small">Free. Runs on your Mac, with AI summaries and alerts.</span>
          {(["arm64", "x64"] as Arch[]).map((a) => (
            <a key={a} role="menuitem" className={`mac-dl-opt${a === arch && mac ? " on" : ""}`} href={downloadHref(a)} onClick={() => setOpen(false)}>
              <span><b>{LABEL[a]}</b><small>{a === "arm64" ? "M1 and later" : "Older Intel Macs (macOS 26 is their last)"}</small></span>
              <small>{mb(info?.files[a]?.size)}</small>
            </a>
          ))}
          <span className="muted small">{mac && sure ? `We picked ${LABEL[arch]} for this Mac.` : "Not sure? Apple menu → About This Mac: “Chip” means Apple silicon; “Processor … Intel” means Intel."}</span>
          <a className="small" href={info?.page ?? "https://github.com/zabriskieone/earnings-sentiment/releases/latest"} target="_blank" rel="noreferrer">All versions and release notes</a>
        </div>
      )}
    </div>
  );
}
