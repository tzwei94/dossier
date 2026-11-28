// Run against the same bundled fetcher as the app, with a local HTTPS fixture.
const assert = require("node:assert/strict");
const https = require("node:https");
const { EventEmitter } = require("node:events");
const { Readable } = require("node:stream");
const id = "5".repeat(32);
const origin = "https://www.mycareersfuture.gov.sg";
const canonical = origin + "/job/information-technology/cloud-engineer-example-" + id;
const job = {
  uuid: id, title: "Cloud Engineer", description: "<p>Maintain the fleet.</p><ul><li>Repair failures.</li></ul><script>HIDDEN_FIELD</script><style>.HIDDEN_FIELD{}</style>",
  status: { jobStatus: "Open" }, postedCompany: { name: "Example", description: "HIDDEN_FIELD" },
  salary: { minimum: 3000, maximum: 4000, type: { salaryType: "Monthly" } },
  metadata: { jobPostId: "MCF-2026-1234567", jobDetailsUrl: canonical, expiryDate: "2026-11-30",
    isHideEmployerName: false, isHideSalary: false, emailRecipient: "HIDDEN_FIELD" },
};

let response, requests = [];
https.get = (url, options, callback) => {
  const outgoing = new EventEmitter();
  requests.push(String(url));
  const incoming = Readable.from([Buffer.from(JSON.stringify(response.body))]);
  Object.assign(incoming, { statusCode: response.status, headers: response.headers || { "content-type": "application/json" } });
  queueMicrotask(() => callback(incoming));
  return outgoing;
};
const { fetchPosting } = require(require("node:path").resolve(process.argv[2]));
const api = 'https://api.mycareersfuture.gov.sg/v2/jobs/' + id;
(async () => {
  response = { status: 200, body: job };
  for (const url of [origin + "/job/" + id, canonical + "?source=MCF#apply", canonical + "/apply/", origin + "/job/engineer-" + id]) {
    requests = [];
    const result = await fetchPosting(url);
    assert.equal(result.ok, true);
    assert.equal(result.url, canonical);
    assert.deepEqual(requests, [api]);
    assert.match(result.text, /Example.*Cloud Engineer/);
    assert.match(result.text, /Maintain the fleet\.\n- Repair failures\./);
    assert.match(result.text, /3,000.*4,000/);
    assert.doesNotMatch(result.text, /HIDDEN_FIELD/);
  }
  response.body = { ...job, status: { jobStatus: "Closed" }, metadata: { ...job.metadata, isHideEmployerName: true, isHideSalary: true, jobDetailsUrl: "https://external.example/" } };
  const closed = await fetchPosting(canonical);
  assert.equal(closed.ok, true);
  assert.match(closed.text, /Closed/);
  assert.match(closed.text, /2026-11-30/);
  assert.doesNotMatch(closed.text, /Example|3,000|4,000|HIDDEN_FIELD/);
  assert.equal(closed.url, origin + "/job/" + id);
  const agencyJob = { ...job, postedCompany: { name: "Agency" }, hiringCompany: { name: "Client" },
    metadata: { ...job.metadata, isPostedOnBehalf: true, isHideHiringEmployerName: false } };
  response.body = agencyJob;
  const visible = await fetchPosting(canonical);
  assert.match(visible.text, /Employer: Client/);
  assert.match(visible.text, /Recruiter: Agency/);
  assert.equal(visible.url, canonical);
  for (const hide of [true, undefined]) {
    response.body = { ...agencyJob, metadata: { ...agencyJob.metadata, isHideHiringEmployerName: hide } };
    const withheld = await fetchPosting(canonical);
    assert.match(withheld.text, /Recruiter: Agency/);
    assert.doesNotMatch(withheld.text, /Client/);
    assert.equal(withheld.url, origin + "/job/" + id);
    response.body = { ...agencyJob, metadata: { ...agencyJob.metadata, isHideEmployerName: hide } };
    const unlistedAgency = await fetchPosting(canonical);
    assert.match(unlistedAgency.text, /Employer: Client/);
    assert.doesNotMatch(unlistedAgency.text, /Agency/);
    assert.equal(unlistedAgency.url, origin + "/job/" + id);
  }
  response.body = { ...job, uuid: "0".repeat(32) };
  assert.equal((await fetchPosting(canonical)).ok, false);
  response = { status: 404, body: {} };
  assert.match((await fetchPosting(canonical)).error, /not found/i);
  response = { status: 302, headers: { location: "https://external.example/" }, body: {} };
  requests = [];
  assert.equal((await fetchPosting(canonical)).ok, false);
  assert.deepEqual(requests, [api]);
  requests = [];
  assert.equal((await fetchPosting(origin + "/search?jobId=" + id)).ok, false);
  assert.deepEqual(requests, []);
})().catch(error => { console.error(error); process.exitCode = 1; });
