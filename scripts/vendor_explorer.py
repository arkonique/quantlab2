"""Fetch pinned browser assets; never run a package manager or vendor scripts."""
import hashlib
import io
import json
from pathlib import Path
import struct
import tarfile
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1] / 'web' / 'vendor'
PACKAGES = [
    ('plotly', '4.3.1', 'https://registry.npmjs.org/plotly.js-strict-dist-min/-/plotly.js-strict-dist-min-4.3.1.tgz', {
        'plotly-strict.min.js': ('plotly-strict.min.js', '96c1883db9f485ca1d90198b60ed354d04b72a8c291c241a89fa916d220e50c9'),
        'LICENSE': ('LICENSE', '8c45d9eaf50c2f72dd9c7ab9ef440788ba58a3538484b5c51c1f17d5128752e7')}),
    ('maplibre', '5.24.1', 'https://registry.npmjs.org/maplibre-gl/-/maplibre-gl-5.24.1.tgz', {
        'dist/maplibre-gl-csp.js': ('maplibre-gl-csp.js', '2835432eb59578c24e9bc7fbcef6f6f03f2af3f60951b940db875125ff617ddb'),
        'dist/maplibre-gl-csp-worker.js': ('maplibre-gl-csp-worker.js', '58534d0ebbe8535cd22d19eb3739788898667390ab9b22b87edfe55b9c85d0a5'),
        'dist/maplibre-gl.css': ('maplibre-gl.css', 'ab1e70d59ec40465bae7e7030da2f3ccf28133fd502e62bd598eefbadfd7a732'),
        'LICENSE.txt': ('LICENSE.txt', 'ee5fc05a0677eaf69601d2c7db0d9ecd6cc27c3abc1d0733bc9ed34707cf8ef2')}),
    ('geotiff', '3.0.5', 'https://registry.npmjs.org/geotiff/-/geotiff-3.0.5.tgz', {
        'dist-browser/geotiff.js': ('geotiff.js', '8cfc01ffc945904766d8fb89f19da7afb799e342834454f5592fbcf0bcfe2db5'),
        'LICENSE': ('LICENSE', 'da0811089f254e909f69f75fa496ca97e5167a8eaa945d9a6bffdd8499b47a49')}),
    ('proj4', '2.23.0', 'https://registry.npmjs.org/proj4/-/proj4-2.23.0.tgz', {
        'dist/proj4.js': ('proj4.js', '3c800c9082229fe58fef68ed458b720ec81d9e9a398e71908275aeaecd76b437'),
        'LICENSE.md': ('LICENSE.md', 'd514fd8b286fc00a5c97a29f8a99b73f1a4053bbdd00c400aee5f24a1b6b301e')})
]


def download(url, limit=16 * 1024 * 1024):
    with urlopen(url, timeout=60) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Pinned asset exceeds download bound')
    return data


def vendor():
    manifest = {'schema': 'quantlab2.vendor.v1', 'assets': []}
    for name, version, url, files in PACKAGES:
        folder = ROOT / name / version
        folder.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(download(url)), mode='r:gz') as archive:
            for source, (filename, expected) in files.items():
                data = archive.extractfile('package/' + source).read()
                digest = hashlib.sha256(data).hexdigest()
                if expected and digest != expected:
                    raise ValueError(f'Checksum mismatch: {name}/{filename}')
                (folder / filename).write_bytes(data)
                manifest['assets'].append({'path': f'{name}/{version}/{filename}', 'bytes': len(data), 'sha256': digest, 'source': url})
    # Official Natural Earth shapefile -> compact GeoJSON; keep only useful IDs.
    url = 'https://naturalearth.s3.amazonaws.com/110m_cultural/ne_110m_admin_0_countries.zip'
    data = download(url)
    if hashlib.sha256(data).hexdigest() != '0f243aeac8ac6cf26f0417285b0bd33ac47f1b5bdb719fd3e0df37d03ea37110':
        raise ValueError('Natural Earth archive changed; review the new release before repinning')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        base = 'ne_110m_admin_0_countries'
        dbf = archive.read(base + '.dbf')
        count, header, record_size = struct.unpack_from('<IHH', dbf, 4)
        fields = []
        for offset in range(32, header - 1, 32):
            item = dbf[offset:offset + 32]
            fields.append((item[:11].split(b'\0')[0].decode('ascii'), item[16]))
        attributes = []
        for index in range(count):
            row, position, props = dbf[header + index * record_size:header + (index + 1) * record_size], 1, {}
            for field, width in fields:
                text = row[position:position + width].decode('utf-8', errors='replace').strip()
                position += width
                if field in {'ADMIN', 'NAME', 'ISO_A3', 'ADM0_A3', 'ISO_A2'}:
                    props[field] = text
            attributes.append(props)
        shp, offset, features = archive.read(base + '.shp'), 100, []
        while offset < len(shp):
            length = struct.unpack_from('>I', shp, offset + 4)[0] * 2
            record = shp[offset + 8:offset + 8 + length]
            kind = struct.unpack_from('<I', record)[0]
            if kind != 5:
                raise ValueError('Expected polygon shapefile')
            parts, points = struct.unpack_from('<II', record, 36)
            starts = list(struct.unpack_from('<' + 'I' * parts, record, 44)) + [points]
            position = 44 + 4 * parts
            coords = [list(struct.unpack_from('<dd', record, position + i * 16)) for i in range(points)]
            # Shapefile exterior rings are clockwise; each starts a new polygon.
            polygons = []
            for start, end in zip(starts, starts[1:]):
                ring = [[round(x, 5), round(y, 5)] for x, y in coords[start:end]]
                area = sum((b[0] - a[0]) * (b[1] + a[1]) for a, b in zip(ring, ring[1:]))
                if area > 0 or not polygons:
                    polygons.append([ring])
                else:
                    polygons[-1].append(ring)
            props = attributes[len(features)]
            features.append({'type': 'Feature', 'id': props['ADM0_A3'], 'properties': props, 'geometry': {'type': 'MultiPolygon', 'coordinates': polygons}})
            offset += length + 8
    folder = ROOT / 'natural-earth' / '5.1.1'
    folder.mkdir(parents=True, exist_ok=True)
    content = json.dumps({'type': 'FeatureCollection', 'features': features}, separators=(',', ':'), ensure_ascii=False).encode()
    (folder / 'countries.geojson').write_bytes(content)
    (folder / 'LICENSE.txt').write_text('Natural Earth map data are in the public domain.\nhttps://www.naturalearthdata.com/about/terms-of-use/\n110m Admin 0 Countries 5.1.1; contemporary de facto boundaries.\nNot historical boundaries or legal advice.\n', encoding='utf-8')
    manifest['assets'].append({'path': 'natural-earth/5.1.1/countries.geojson', 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(), 'source': url, 'source_zip_sha256': hashlib.sha256(data).hexdigest()})
    (ROOT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'assets': len(manifest['assets']), 'bytes': sum(item['bytes'] for item in manifest['assets']), 'countries': len(features)}))


if __name__ == '__main__':
    vendor()
