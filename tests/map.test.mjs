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

test("local employers use their verified town and national employers use hiring sites", async () => {
  const roles = [{source:"city", name:"City", _cities:["AB|Acheson"]},
    {source:"national", name:"National", _cities:["AB|Edmonton","ON|Sudbury"]}];
  const result = await locations(roles, {}, towns, j=>j.name, setImmediate, ()=>true, new Map([["city","AB|Edmonton"]]));
  assert.deepEqual(result.towns.map(t=>[t.label,[...t.employers.keys()]]),
    [["Edmonton, AB",["City","National"]],["Sudbury, ON",["National"]]]);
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
const {groups, totals, project, coordinates, streetTiles, distanceStep} =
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
