/* The build line: what the record says, in the page's own words.

   The record is docs/build.json, written by scripts/write_build_identity.py before the commit that
   carries it. The fleet standard is `commit`, `generated`, `files`, and the reader renders
   "build <short> generated <when>, <n> files hashed" from exactly those keys - no second spelling of
   the short sha, and nothing derived from a field that might not be there.

   A fetch that fails, or a record missing a key, renders "build record unavailable" and stops. A
   half-filled line - "build  generated , 0 files hashed" - looks like a stamp and is worse than
   saying nothing, which is what ganana served for its first hour. */
(function () {
  var line = document.getElementById("build-line");
  if (!line) return;
  function say(text) { line.textContent = text; }
  fetch("build.json", { cache: "no-store" })
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(function (b) {
      var commit = b && b.commit, generated = b && b.generated, files = b && b.files;
      if (typeof commit !== "string" || !/^[0-9a-f]{40}$/.test(commit)) throw new Error("no commit");
      if (typeof generated !== "string" || !generated) throw new Error("no generated");
      var count = files && typeof files === "object" ? Object.keys(files).length : 0;
      if (!count) throw new Error("no files");
      say("build " + commit.slice(0, 7) + " generated " + generated + ", " + count + " files hashed");
    })
    .catch(function () { say("build record unavailable"); });
})();
