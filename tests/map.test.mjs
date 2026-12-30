import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
const code = readFileSync(new URL("../ui/map.js", import.meta.url), "utf8");
const {locations, unconfirmed, reasonOf} = await import("data:text/javascript," + encodeURIComponent(code));

const towns = JSON.parse(gunzipSync(readFileSync(new URL("../ui/towns.gz", import.meta.url))));
const jobs = [
  {name: "College", _cities: ["AB|Edmonton", "AB|Edmonton", "ON|Sudbury"]},
  {name: "College", _cities: ["AB|Edmonton", "AB|Acheson"]},
  {name: "City", _cities: ["AB|Edmonton"]},
  {name: "Unconfirmed", _cities: []},
  {name: "Unknown", _cities: ["AB|Unknown"]},
];
const group = filter => locations(jobs, filter, towns, j => j.name, setImmediate, () => true);

test("an employer stands in every town where it has a job, and nowhere else", async () => {
  const roles = [{name: "Northern Health", _cities: ["BC|Terrace"]}, {name: "Northern Health", _cities: ["BC|Fort St. John"]},
    {name: "Northern Health", _cities: []}, {name: "National", _cities: ["AB|Edmonton", "ON|Sudbury"]}];
  const result = await locations(roles, {}, towns, j => j.name, setImmediate, () => true);
  assert.deepEqual(result.towns.map(t => [t.label, [...t.employers.keys()]]),
    [["Terrace, BC", ["Northern Health"]], ["Fort St. John, BC", ["Northern Health"]], ["Edmonton, AB", ["National"]], ["Sudbury, ON", ["National"]]]);
  assert.equal(result.employerCount, 2);
});

test("a city's search also shows its districts", async () => {
  const roles = [{name: "A", _cities: ["ON|Scarborough"]}, {name: "B", _cities: ["ON|Toronto"]}, {name: "C", _cities: ["ON|Ottawa"]}];
  const result = await locations(roles, {place: "ON|Toronto", within: {"ON|Scarborough": "ON|Toronto"}}, towns, j => j.name, setImmediate, () => true);
  assert.deepEqual(result.towns.map(t => t.label), ["Scarborough, ON", "Toronto, ON"]);
});

test("jobs with an unconfirmed location are listed by province, then remote, then Canada, and never get a pin", () => {
  const open = [{name: "A", unsure: "province:ON", _cities: []}, {name: "A", unsure: "several:AB,ON", _cities: []},
    {name: "B", unsure: "remote:ON", _cities: []}, {name: "C", unsure: "none", _cities: []},
    {name: "C", unsure: "more:AB", _cities: ["AB|Edmonton"]}];
  const result = unconfirmed(open, {}, towns, {AB: "Alberta", ON: "Ontario"}, j => j.name);
  assert.deepEqual(result.groups.map(g => [g.label, g.jobs.length, g.employers.size]),
    [["Alberta", 2, 2], ["Ontario", 2, 1], ["Remote", 1, 1], ["Canada", 1, 1]]);
  assert.equal(result.total, 5);                           // the job open in two provinces counts once
  assert.equal(result.off, 4);                             // one of them has a pin for the town that is named
  assert.deepEqual(open.map(reasonOf),
    ["Province only", "Several locations, not named", "Remote", "No location given", "More locations, not named"]);
});

test("every place the board can name has a centre on the map", () => {
  const rows = readFileSync(new URL("../pipeline/canada.tsv", import.meta.url), "utf8").split("\n").filter(row => row && row[0] !== "#");
  for (const row of rows) {
    const [code, name, lat, lon, kind, , , near] = row.split("\t"), id = `${code}|${name}${near ? ` (near ${near})` : ""}`;
    if (kind === "part") continue;                         // a neighbourhood counts as its city
    assert.ok(towns[id], id);
    assert.ok(Math.abs(towns[id][0] - lat) < .001 && Math.abs(towns[id][1] - lon) < .001, id);
  }
});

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
const {groups, totals, prepare, project, coordinates, streetTiles, distanceStep} =
  await import("data:text/javascript," + encodeURIComponent(code));

test("street tiles cover the same town centres as the projected hiring map", () => {
  for (const [lat,lon] of [[55,-96], [53.55,-113.47], [43.65,-79.38], [47.56,-52.71], [68.36,-133.72]]) {
    const {x:cx,y:cy} = project(lat,lon);
    const [a,b] = coordinates(cx,cy);
    assert.ok(Math.abs(lat-a)<1e-7 && Math.abs(lon-b)<1e-7);
    for (const scale of [1.5,55,160,1500]) {
      const keys = streetTiles({cx,cy,w:1400,h:900,scale});
      assert.ok(keys.length && keys.length<=20);
      const z = Number(keys[0].split("/")[0]), n = 2**z;
      assert.ok(z <= 14);
      const col = Math.floor((lon+180)*n/360);
      const row = Math.floor(n*(1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)/2);
      assert.ok(keys.includes([z,col,row].join("/")));
    }
  }
});

test("country overview needs no tiles and street distances stay readable down to 50 metres", () => {
  const view = {w:1200,h:800,cx:0,cy:0};
  assert.deepEqual(streetTiles({...view,scale:.25}),[]);
  assert.deepEqual(streetTiles({...view,scale:50,cx:20000}),[]);
  assert.deepEqual(distanceStep(1500),{km:.05,width:75});
  assert.deepEqual(distanceStep(60),{km:1,width:60});
});

test("the map made ready in slices has the same groups and counts as in one go", async () => {
  const names = Object.keys(towns).slice(0, 400);
  const many = Array.from({length: 3000}, (_, i) => ({name: "E" + i % 170, _cities: [names[i * 7 % 400], ...(i % 5 ? [] : [names[i * 11 % 400], names[i * 13 % 400]])]}));
  const make = () => locations(many, {}, towns, j => j.name, setImmediate, () => true);
  const [plain, sliced] = [await make(), await make()];
  const others = await prepare(sliced, {}, Supercluster, setImmediate, () => true);
  assert.deepEqual([...sliced.levels.keys()], [2, 3]);
  await others();
  const told = points => points.map(p => [p.x, p.y, p.jobs, p.employers, p.members.map(t => t.label)]);
  for (let level = 2; level <= 14; level++) {
    assert.deepEqual(told(sliced.levels.get(level)), told(groups(plain, Supercluster, level)));
    for (const p of sliced.levels.get(level)) assert.equal(p.jobs, new Set(p.members.flatMap(t => t.jobs)).size);
  }
  assert.equal(await prepare(await make(), {}, Supercluster, setImmediate, () => false), undefined);      // closed meanwhile
});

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
  const job = {name: "College", _cities: ["ON|Trenton", "ON|Quinte West"]};
  const result = await locations([job], {}, towns, j => j.name, setImmediate, () => true);
  const [group] = groups(result, Supercluster, 11);
  assert.equal(group.members.length, 2);
  assert.deepEqual(totals(group.members), {jobs: 1, employers: 1});
});
