import "server-only";
import { FETCH_MESSAGES, fetchHtml, fetchPosting as fetchGenericPosting, visibleDescriptionText, type FetchedPosting } from "./posting-fetch";

const site = "https://www.mycareersfuture.gov.sg";
const api = "https://api.mycareersfuture.gov.sg/v2/jobs/";
const invalidPosting = { ok: false, error: "MyCareersFuture did not return the requested job description." } as const;

function isJobSite(url: URL): boolean {
  return /^(?:www\.)?mycareersfuture\.gov\.sg\.?$/i.test(url.hostname);
}

// The official router accepts /job/:id and /job/:category/:id,
// with an optional title slug in :id and an optional /apply suffix.
function jobId(url: URL): string | undefined {
  return /^\/job\/(?:[^/]+\/)?(?:[^/]+-)?([a-f0-9]{32})(?:\/apply)?\/?$/i.exec(url.pathname)?.[1].toLowerCase();
}

type Job = {
  uuid?: string; title?: string; description?: string; status?: { jobStatus?: string };
  postedCompany?: { name?: string }; hiringCompany?: { name?: string };
  salary?: { minimum?: number; maximum?: number; type?: { salaryType?: string } };
  metadata?: { jobPostId?: string; jobDetailsUrl?: string; expiryDate?: string; isHideEmployerName?: boolean; isPostedOnBehalf?: boolean; isHideHiringEmployerName?: boolean; isHideSalary?: boolean };
};

function publicLink(id: string, candidate?: string): string {
  const url = typeof candidate === "string" ? URL.parse(candidate) : null;
  if (url && url.origin === site && !url.username && !url.password && jobId(url) === id) return site + url.pathname;
  return site + "/job/" + id;
}

function displaySalary(salary: Job["salary"]): string {
  const minimum = salary?.minimum, maximum = salary?.maximum;
  const amounts = [...new Set([minimum, maximum])]
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value) && value > 0)
    .map(value => "S$" + value.toLocaleString("en-SG"));
  if (!amounts.length) return "";
  return [amounts.join("–"), salary?.type?.salaryType].filter(Boolean).join(" ");
}

async function fetchMcfJob(id: string): Promise<FetchedPosting> {
  // Never forward the supplied host, path, search parameters or headers to the API.
  const page = await fetchHtml(api + id, { jsonOnly: true });
  if (!page.ok) return page.status === 404 ? { ok: false, error: "This MyCareersFuture posting was not found." } : { ok: false, error: page.error };
  let job: Job;
  try { job = JSON.parse(page.html); } catch { return invalidPosting; }
  if (!job || job.uuid !== id || typeof job.title !== "string" || !job.title.trim() || typeof job.description !== "string") return invalidPosting;
  const description = visibleDescriptionText(job.description);
  if (!description) return invalidPosting;

  // Whitelist display fields. API records also include internal identifiers,
  // contact data and details that the employer can withhold from the public.
  const metadata = job.metadata ?? {};
  const postedCompany = metadata.isHideEmployerName === false ? job.postedCompany?.name : undefined;
  const onBehalf = metadata.isPostedOnBehalf === true;
  const hiringCompany = onBehalf && metadata.isHideHiringEmployerName === false ? job.hiringCompany?.name : undefined;
  const heading = onBehalf ? job.title : [postedCompany, job.title].filter(Boolean).join(": ");
  const companies = [hiringCompany && "Employer: " + hiringCompany, onBehalf && postedCompany && "Recruiter: " + postedCompany].filter(Boolean).join("\n");
  const canUseSlug = metadata.isHideEmployerName === false && (!onBehalf || metadata.isHideHiringEmployerName === false);
  const reference = /^MCF-\d{4}-\d+$/.test(metadata.jobPostId ?? "") ? metadata.jobPostId : undefined;
  const closing = /^\d{4}-\d{2}-\d{2}$/.test(metadata.expiryDate ?? "") ? "Closing date: " + metadata.expiryDate : undefined;
  const facts = [reference, job.status?.jobStatus, closing, metadata.isHideSalary === false && displaySalary(job.salary)].filter(Boolean);
  return { ok: true, text: [heading, companies, facts.join(" · "), description].filter(Boolean).join("\n\n"), source: "structured", url: publicLink(id, canUseSlug ? metadata.jobDetailsUrl : undefined) };
}

export async function fetchPosting(link: string): Promise<FetchedPosting> {
  const url = URL.parse(link);
  if (!url || !isJobSite(url)) return fetchGenericPosting(link);
  if (!["http:", "https:"].includes(url.protocol) || url.port || url.username || url.password) return { ok: false, error: FETCH_MESSAGES.notWeb };
  const id = jobId(url);
  return id ? fetchMcfJob(id) : { ok: false, error: "Paste the link to an individual MyCareersFuture job posting." };
}
