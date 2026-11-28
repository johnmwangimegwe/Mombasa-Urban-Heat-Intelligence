
// ====================================================
// MOMBASA URBAN HEAT INTELLIGENCE
// Sentinel-2 Satellite Imagery
// Google Earth Engine
// ====================================================

// 1. Load administrative boundaries

var counties = ee.FeatureCollection(
    'WM/geoLab/geoBoundaries/600/ADM1'
);

var mombasa = counties
    .filter(ee.Filter.eq('shapeGroup', 'KEN'))
    .filter(ee.Filter.eq('shapeName', 'Mombasa'));

// 2. Configure map

Map.setCenter(39.6682, -4.0435, 11);
Map.setOptions('HYBRID');

print('Mombasa boundary count:', mombasa.size());

// 3. Cloud masking function

function maskClouds(image) {
    var scl = image.select('SCL');

    var mask = scl.neq(0)
        .and(scl.neq(1))
        .and(scl.neq(3))
        .and(scl.neq(7))
        .and(scl.neq(8))
        .and(scl.neq(9))
        .and(scl.neq(10))
        .and(scl.neq(11));

    return image.updateMask(mask);
}

// 4. Verify boundary before processing

mombasa.size().evaluate(function(count, error) {

    if (error || !count) {
        print('ERROR: Mombasa boundary not found.');
        return;
    }

    var roi = mombasa.geometry();

    // 5. Retrieve Sentinel-2 imagery

    var sentinel = ee.ImageCollection(
        'COPERNICUS/S2_SR_HARMONIZED'
    )
        .filterBounds(roi)
        .filterDate('2025-01-01', '2025-04-01')
        .filter(
            ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 40)
        )
        .map(maskClouds);

    print('Available satellite images:', sentinel.size());

    // 6. Check that satellite images exist

    sentinel.size().evaluate(function(imageCount, imageError) {

        if (imageError || !imageCount) {
            print('ERROR: No satellite images found.');
            return;
        }

        // 7. Generate satellite composite

        var image = sentinel.median().clip(roi);

        // 8. Natural colour visualization

        var rgb = {
            bands: ['B4', 'B3', 'B2'],
            min: 0,
            max: 3000,
            gamma: 1.2
        };

        // 9. Display satellite imagery

        Map.addLayer(
            image,
            rgb,
            'Mombasa Sentinel-2 Imagery'
        );

        // 10. Display county boundary

        Map.addLayer(
            mombasa.style({
                color: 'FF0000',
                fillColor: '00000000',
                width: 3
            }),
            {},
            'Mombasa County Boundary'
        );

        // 11. Centre the map

        Map.centerObject(mombasa, 11);

        // 12. Print results

        print('Mombasa County:', mombasa);

        print(
            'Mombasa area (km²):',
            roi.area(1).divide(1000000)
        );

        print('Satellite data retrieved successfully.');

        print('Google Earth Engine connection successful.');
    });
});
