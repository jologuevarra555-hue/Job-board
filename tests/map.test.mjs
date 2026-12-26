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

const lib = readFileSync(new URL("../ui/clusters.js", import.meta.url), "utf8");
const {default: Supercluster} = await import("data:text/javascript," + encodeURIComponent(lib));
const {groups, totals} = await import("data:text/javascript," + encodeURIComponent(code));

test("cluster counts are distinct within a group and split back into individual towns", async () => {
  const result = await group({});
  assert.equal(result.employerCount, 2);
  assert.deepEqual(totals(result.towns), {jobs: 3, employers: 2});
  const clusters = groups(result, Supercluster, 3);
  assert.equal(clusters.length, 2);
  const near = clusters.find(p => p.members.length === 2);
  assert.deepEqual(totals(near.members), {jobs: 3, employers: 2});
  assert.equal(groups(result, Supercluster, 3), clusters);
  const split = groups(result, Supercluster, 14);
  assert.equal(split.length, 3);
  assert.deepEqual(new Set(split.flatMap(p => p.members)), new Set(result.towns));
});

test("two names for the same location can be explored together without double counting", async () => {
  const job = {name: "College", _cities: ["ON|Sudbury", "ON|Greater Sudbury"]};
  const result = await locations([job], {}, towns, j => j.name, setImmediate, () => true);
  const [group] = groups(result, Supercluster, 11);
  assert.equal(group.members.length, 2);
  assert.deepEqual(totals(group.members), {jobs: 1, employers: 1});
});
