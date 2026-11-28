const assert = require("node:assert/strict");
const { fetchPosting, isPublicAddress } = require(require("node:path").resolve(process.argv[2]));

(async () => {
  for (const url of [
    "http://127.0.0.1/", "http://localhost/", "http://[::ffff:7f00:1]/",
    "http://[2002:7f00:1::]/", "http://[64:ff9b:1::1]/", "http://[::127.0.0.1]/",
    "http://169.254.169.254/", "http://192.168.1.1/", "https://1.1.1.1:6380/",
  ]) {
    const result = await fetchPosting(url);
    assert.equal(result.ok, false, url);
    assert.match(result.error, /your own network|standard web ports/i, url);
  }
  for (const address of ["192.88.99.1", "2001::1", "2002::1", "3fff::1", "::ffff:8.8.8.8"]) {
    assert.equal(isPublicAddress(address), false, address);
  }
  for (const address of ["1.1.1.1", "8.8.8.8", "2606:4700::1111"]) {
    assert.equal(isPublicAddress(address), true, address);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
