/* 坐标转换：WGS-84 / GCJ-02 / BD-09 */
window.Geo = (function () {
  const A = 6378245.0;
  const EE = 0.00669342162296594323;
  const PI = Math.PI;

  function tLat(x, y) {
    let r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
    r += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0;
    r += (20.0 * Math.sin(y * PI) + 40.0 * Math.sin(y / 3.0 * PI)) * 2.0 / 3.0;
    r += (160.0 * Math.sin(y / 12.0 * PI) + 320 * Math.sin(y * PI / 30.0)) * 2.0 / 3.0;
    return r;
  }

  function tLon(x, y) {
    let r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
    r += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0;
    r += (20.0 * Math.sin(x * PI) + 40.0 * Math.sin(x / 3.0 * PI)) * 2.0 / 3.0;
    r += (150.0 * Math.sin(x / 12.0 * PI) + 300.0 * Math.sin(x / 30.0 * PI)) * 2.0 / 3.0;
    return r;
  }

  function outOfChina(lat, lon) {
    return !(lon > 73.66 && lon < 135.05 && lat > 3.86 && lat < 53.55);
  }

  function wgs2gcj(lat, lon) {
    if (outOfChina(lat, lon)) return { lat, lon };
    let dLat = tLat(lon - 105.0, lat - 35.0);
    let dLon = tLon(lon - 105.0, lat - 35.0);
    const radLat = lat / 180.0 * PI;
    let magic = Math.sin(radLat);
    magic = 1 - EE * magic * magic;
    const sqrtMagic = Math.sqrt(magic);
    dLat = (dLat * 180.0) / ((A * (1 - EE)) / (magic * sqrtMagic) * PI);
    dLon = (dLon * 180.0) / (A / sqrtMagic * Math.cos(radLat) * PI);
    return { lat: lat + dLat, lon: lon + dLon };
  }

  function gcj2wgs(lat, lon) {
    if (outOfChina(lat, lon)) return { lat, lon };
    let wLat = lat, wLon = lon;
    for (let i = 0; i < 8; i++) {
      const g = wgs2gcj(wLat, wLon);
      wLat += lat - g.lat;
      wLon += lon - g.lon;
      if (Math.abs(lat - g.lat) < 1e-10 && Math.abs(lon - g.lon) < 1e-10) break;
    }
    return { lat: wLat, lon: wLon };
  }

  function gcj2bd(lat, lon) {
    const z = Math.sqrt(lon * lon + lat * lat) + 0.00002 * Math.sin(lat * PI * 3000.0 / 180.0);
    const theta = Math.atan2(lat, lon) + 0.000003 * Math.cos(lon * PI * 3000.0 / 180.0);
    return { lat: z * Math.sin(theta) + 0.006, lon: z * Math.cos(theta) + 0.0065 };
  }

  function bd2gcj(lat, lon) {
    const x = lon - 0.0065, y = lat - 0.006;
    const z = Math.sqrt(x * x + y * y) - 0.00002 * Math.sin(y * PI * 3000.0 / 180.0);
    const theta = Math.atan2(y, x) - 0.000003 * Math.cos(x * PI * 3000.0 / 180.0);
    return { lat: z * Math.sin(theta), lon: z * Math.cos(theta) };
  }

  function toWgs(lat, lon, system) {
    if (system === 'gcj02') return gcj2wgs(lat, lon);
    if (system === 'bd09') return gcj2wgs(bd2gcj(lat, lon).lat, bd2gcj(lat, lon).lon);
    return { lat, lon };
  }

  return { wgs2gcj, gcj2wgs, gcj2bd, bd2gcj, toWgs, outOfChina };
})();
