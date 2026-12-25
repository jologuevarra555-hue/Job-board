import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
const code = readFileSync(new URL("../ui/map.js", import.meta.url), "utf8");
const {locations} = await import("data:text/javascript," + encodeURIComponent(code));

const towns = JSON.parse(gunzipSync(readFileSync(new URL("../ui/towns.gz", import.meta.url))));
Object.assign(towns, JSON.parse(readFileSync(new URL("../ui/town-centres.json", import.meta.url), "utf8")));
const jobs = [
  {name: "College", _cities: ["AB|Edmonton", "AB|Edmonton", "ON|Sudbury"]},
  {name: "College", _cities: ["AB|Edmonton", "AB|Acheson"]},
  {name: "City", _cities: ["AB|Edmonton"]},
  {name: "Unconfirmed", _cities: []},
  {name: "Unknown", _cities: ["AB|Unknown"]},
];
const group = filter => locations(jobs, filter, towns, j => j.name, setImmediate, () => true);

test("one placement per listed town and one employer per town, regardless of posting count", async () => {
  const result = await group({});
  assert.equal(result.mapped, 3);
  assert.deepEqual(result.towns.map(t => [t.label, t.jobs.length, t.employers.size]),
    [["Edmonton, AB", 3, 2], ["Sudbury, ON", 1, 1], ["Acheson, AB", 1, 1]]);
  assert.deepEqual(result.towns[0].employers.get("College"), jobs.slice(0, 2));
  assert.equal(result.towns[1].jobs[0], jobs[0]);
});

test("multi-town jobs only count inside the chosen province, town or distance", async () => {
  for (const filter of [{province: "ON"}, {place: "ON|Sudbury"},
    {nearby: {map: new Map([["ON|Sudbury", 25], ["AB|Edmonton", 26]]), km: 25}}]) {
    const result = await group(filter);
    assert.equal(result.mapped, 1);
    assert.deepEqual(result.towns.map(t => t.label), ["Sudbury, ON"]);
  }
});
