import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def check_time(tmp_path):
    if not shutil.which('node'):
        pytest.skip('Node.js is unavailable.')
    (tmp_path / 'package.json').write_text('{"type":"module"}')

    def check(module, script):
        name = module + '.js'
        shutil.copyfile(Path(__file__).parents[1] / 'viewer' / name, tmp_path / name)
        preamble = "import assert from 'node:assert/strict';\n"
        subprocess.run(['node', '--input-type=module', '-e', preamble + script], cwd=tmp_path, check=True)

    return check


def test_timeline(check_time):
    check_time('timeline', """
        import {timeline} from './timeline.js';
        globalThis.location = {origin:'https://example.org'};
        globalThis.document = {addEventListener() {}};
        const ctx = {tool(){},style(){},onUpdate(){},host:{append(){}},button:()=>({})};
        timeline(ctx);
        const {samples,at,load,scene,pool} = ctx.archive;
        const row = {time:7300,snapshot:'data/snapshots/1234567890abcdef.json'};
        const region = {url:location.origin + '/world/x/',latest:{assets:'assets/1234567890abcdef/'},
          data:{region:{id:'x'},products:[
            {kind:'visual',time:'1970-01-01',file:'satellite.jpg'},
            {kind:'visual',time:'1970-01-02',file:'product-1234567890abcdef.png'},
            {kind:'visual',time:'1970-01-01T01:00Z',file:'../other.jpg'}],
            history:[row,{...row,time:10},{...row,snapshot:'../secret'}]}};
        assert.deepEqual(samples(region).map(x=>x.time),[10,7300]);
        assert.equal(at(region,7300),row);
        assert.equal(at(region,7299),undefined);
        assert.equal(at(region,10900),undefined);
        assert.equal(scene(region,7300).url,location.origin+'/world/x/'+region.latest.assets+'satellite.jpg');
        const data = {version:1,received:7300,region:{id:'x'},events:[],sources:[]};
        let fetched = 0;
        ctx.read = async url => {assert.equal(url,region.url+row.snapshot);fetched++;return data;};
        assert.equal((await load(region,row)).received,7300);
        await assert.rejects(load(region,{...row,snapshot:'../secret'}));
        assert.equal(fetched,1);
        data.region.id = 'y';
        await assert.rejects(load(region,row));
        region.denied = true;
        await assert.rejects(load(region,row));
        assert.equal(fetched,2);
        let pending = 0, peak = 0;
        await pool([1,2,3,4,5,6],async () => {
          peak = Math.max(peak,++pending);
          await Promise.resolve();
          pending--;
        });
        assert.equal(peak,3);
    """)


def test_observation_coverage(check_time):
    check_time('coverage-grid', """
        import {coverageState} from './coverage-grid.js';
        const circle = {time:10,circles:[[0,179.75,60]],status:'empty'};
        const box = {time:20,boxes:[[179,-1,-179,1]],status:'failed'};
        assert.equal(coverageState([-179.9,0],[circle]),'Searched');
        assert.equal(coverageState([179.9,0],[box,circle]),'Failed');
        assert.equal(coverageState([10,50],[circle,box]),'Unknown');
        assert.equal(coverageState([10,50],[]),'Unknown');
        assert.equal(coverageState([179.9,0],[{...circle,status:'idle'}]),'Old');
        assert.equal(coverageState([179.9,0],[{...circle,status:'partial'}]),'Partial');
    """)


def test_observation_sources(check_time):
    check_time('coverage-grid', """
        import {viewData} from './coverage-grid.js';
        const sources = ['a','b'].map(id=>({id,category:'aviation',max_age:50,success:100}));
        const row = {id:'xx',category:'aviation',source:'a',feeds:['a','b'],metric:'transport',
          identity:'ICAO 000001',time:100,geometry:{type:'Point',coordinates:[1,2]}};
        const data = {sources,events:[row,{...row,id:'yy',time:120}]};
        const ctx = {regions:()=>[{data},{data,denied:true}],replayTime:()=>0,time:()=>130,valid:()=>true};
        const result = () => viewData(ctx,'aviation','b').positions;
        assert.equal(result().size,1);
        assert.equal(result().get(row.identity).time,120);
        assert.equal(result().get(row.identity).stale,false);
        ctx.time = () => 180;
        assert.equal(result().get(row.identity).stale,true);
        ctx.replayTime = () => 175;
        assert.equal(result().size,0);
    """)


def test_compare_map(check_time):
    check_time('compare-map', """
        import {comparisonSample} from './compare-map.js';
        const sources = [{id:'a',category:'aviation',max_age:50,success:150}];
        const flight = {id:'x',category:'aviation',metric:'transport',source:'a',time:150,
          identity:'ICAO 000001',geometry:{type:'Point',coordinates:[1,2]}};
        const events = [flight,{...flight,time:155},{...flight,time:170},
          {id:'loss',time:150,metric:'morning_outage_mw',value:100}];
        const {points,items} = comparisonSample({sources,events},160);
        assert.equal(points.length,1);
        assert.equal(points[0].time,155);
        assert.equal(items.get('Aircraft'),1);
        assert.equal(items.get('Ships'),'--');
        assert.equal(items.get('Power cut'),'100 MW');
        assert.equal(comparisonSample({sources,events},240).items.get('Aircraft'),'--');
        assert.equal(comparisonSample({sources,events:[]},160).items.get('Aircraft'),0);
    """)


def test_density_cells(check_time):
    check_time('density', """
        import {trafficCells,aggregateCells} from './density.js';
        const flight = {id:'x',category:'aviation',metric:'transport',source:'a',time:4000,
          identity:'ICAO 000001',geometry:{type:'Point',coordinates:[1,2]},
          track:[[30,0,0],[3900,1.0001,2],[3960,2,2],[4100,3,3]]};
        const data = {events:[flight,flight],sources:[{id:'a',category:'aviation',success:4000,max_age:300}],
          coverage:[{source:'a',category:'aviation',boxes:[[0,1,3,4]],status:'ok'}]};
        const current = trafficCells(data,'aviation',4000);
        assert.equal(current.cells.size,2);
        for (const cell of current.cells.values()) assert.equal(cell.count,1);
        assert.equal(trafficCells(data,'maritime',4000),undefined);
        assert.equal(trafficCells(data,'aviation',5000),undefined);
        const hours = new Map([[50,current],[26,{...current,cells:new Map()}]]);
        assert.equal(aggregateCells(hours,50,6,false).matched,1);
        assert.equal(aggregateCells(hours,50,6,true).peak,1);
        hours.get(26).signature = 'other';
        assert.equal(aggregateCells(hours,50,6,true).matched,0);
        hours.set(26,current);
        assert.equal(aggregateCells(hours,50,6,true).peak,0);
    """)
