async function report(value) {
  const result = await fetch('/api/status?macbench=' + encodeURIComponent(JSON.stringify(value)), {
    cache: 'no-store',
  });
  if (!result.ok) throw Error('Cannot record the Mac test.');
}

async function measureBoard(map) {
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const canvas = map.getCanvas();
  while (document.getElementById('boot')) await frame();
  await frame();
  await frame();
  await report({ready: [canvas.width, canvas.height]});
  await new Promise(resolve => setTimeout(resolve, 5000));
  const features = Array.from({length: 1000}, (_, i) => ({
    type: 'Feature',
    geometry: {type: 'Point', coordinates: [i % 40 + 10, Math.floor(i / 40) + 18]},
    properties: {},
  }));
  map.addSource('sample', {type: 'geojson', data: {type: 'FeatureCollection', features}});
  map.addLayer({id: 'sample', type: 'circle', source: 'sample', paint: {'circle-radius': 3}});
  const visible = () => map.queryRenderedFeatures({layers: ['sample']}).length;
  map.jumpTo({center: [20, 30], zoom: 2.1});
  while (!map.isSourceLoaded('sample') || visible() < features.length) await frame();
  const elapsed = [];
  for (let i = 1; i <= 60; i++) {
    const rendered = new Promise(resolve => map.once('render', resolve));
    const start = performance.now();
    map.jumpTo({center: [20 + i / 3, 30], zoom: 2.1 + i / 240});
    await rendered;
    elapsed.push(performance.now() - start);
  }
  while (!map.isSourceLoaded('sample') || visible() < features.length) await frame();
  await report({elapsed, visible: visible()});
}
