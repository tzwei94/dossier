const assert = require("node:assert/strict");
const { postingFromHtml } = require(require("node:path").resolve(process.argv[2]));

const job = new URL("https://www.linkedin.com/jobs/view/123456789/");
const description = "Build and operate test infrastructure. ".repeat(8).trim();
const clutter = "Sign in to create a job alert. Browse similar jobs. ".repeat(7);
const main = content => '<main><p>' + clutter + '</p>' + content + '</main>';
const fallback = main('<h1 class="top-card-layout__title">Engineer</h1>' +
  '<a class="topcard__org-name-link">Example Company</a>' +
  '<div class="description__text"><div class="show-more-less-html__markup">' +
  description + '</div></div>');
const structured = '<script type="application/ld+json">' + JSON.stringify({
  "@type": "JobPosting", title: "Structured title", description,
}) + '</script>';

assert.deepEqual(postingFromHtml(fallback, job), { source: "page", text: "Example Company: Engineer\n\n" + description });
assert.equal(postingFromHtml(main("This job is no longer available"), job), null);
assert.equal(postingFromHtml(main("Sign in"), new URL("https://sg.linkedin.com/authwall")), null);
assert.equal(postingFromHtml(structured + fallback, job).source, "structured");
assert.ok(postingFromHtml(main("Apply"), new URL("https://example.com/job")).text.includes(clutter.trim()));
