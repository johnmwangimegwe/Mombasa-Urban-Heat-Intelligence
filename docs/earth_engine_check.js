// Independent Earth Engine Code Editor cross-check. Inspect raw acquisitions and QA.
// Change dates to match the Python audit. Independent explicit area aggregation and monthly screening cross-check.
var start = '2025-01-01', end = '2025-04-01';
var county = ee.FeatureCollection('WM/geoLab/geoBoundaries/600/ADM1')
  .filter(ee.Filter.eq('shapeGroup','KEN')).filter(ee.Filter.eq('shapeName','Mombasa'));
Map.centerObject(county,11);
var roi = county.geometry();
var all = ee.ImageCollection('LANDSAT/LC08/C02/T1_L2')
  .merge(ee.ImageCollection('LANDSAT/LC09/C02/T1_L2')).filterBounds(roi).filterDate(start,end);
var raw = all.filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'));
var wc = ee.ImageCollection('ESA/WorldCover/v200').first().select('Map');
var nativeLand = wc.neq(80).and(ee.Image('JRC/GSW1_4/GlobalSurfaceWater').select('occurrence').unmask(0).lt(90)).unmask(0,false).setDefaultProjection('EPSG:32737',null,10);
var land = nativeLand.reduceResolution({reducer:ee.Reducer.mean(),maxPixels:1024}).reproject('EPSG:32737',null,100).gte(0.8);
function prep(i){
  var qa=i.select('QA_PIXEL'), st=i.select('ST_B10'), e=i.select('ST_EMIS');
  var lst=st.multiply(0.00341802).add(149).subtract(273.15);
  var valid=st.gt(0).and(e.gt(0)).and(qa.bitwiseAnd(63).eq(0)).and(qa.bitwiseAnd(128).eq(0))
    .and(qa.rightShift(8).bitwiseAnd(3).lt(2)).and(i.select('QA_RADSAT').eq(0))
    .and(i.select('ST_QA').multiply(0.01).lte(3)).and(i.select('ST_CDIST').multiply(0.01).gte(1))
     .and(lst.gte(-60)).and(lst.lte(90));
  var src=st.projection();
  var sourceLand=nativeLand.reduceResolution({reducer:ee.Reducer.mean(),maxPixels:1024}).reproject(src).gte(.8);
  var v=lst.updateMask(valid).updateMask(sourceLand).setDefaultProjection(src);
  var support=v.mask().unmask(0,false).setDefaultProjection(src).reduceResolution({reducer:ee.Reducer.mean(),maxPixels:1024}).reproject('EPSG:32737',null,100);
  return ee.Image(v.reduceResolution({reducer:ee.Reducer.mean(),maxPixels:1024}).reproject('EPSG:32737',null,100).updateMask(support.gte(.8)).updateMask(land).rename('lst').toFloat().copyProperties(i,['system:time_start','LANDSAT_PRODUCT_ID']));
}
print('County features',county.size());print('All processing levels',all.aggregate_histogram('PROCESSING_LEVEL'));
print('Thermal products',raw.aggregate_array('LANDSAT_PRODUCT_ID'));
raw.size().evaluate(function(n){
  if(!n){print('No L2SP products');return;}
  var processed=raw.map(prep).cast({lst:'float'},['lst']);
  var dates=ee.List(raw.aggregate_array('system:time_start')).map(function(t){return ee.Date(t).format('YYYY-MM-dd');}).distinct().sort();
  var daily=ee.ImageCollection.fromImages(dates.map(function(d){d=ee.Date(d);return processed.filterDate(d,d.advance(1,'day')).median().setDefaultProjection('EPSG:32737',null,100).set('system:time_start',d.millis());}));
  daily=daily.cast({lst:'float'},['lst']);
  var count=daily.count().unmask(0).clip(roi);
  // Independent equivalent strict monthly estimator (one county, same criteria).
  var windows=[], months=[], from=new Date(start+'T00:00:00Z'), until=new Date(end+'T00:00:00Z');
  var nDays=Math.round((until-from)/86400000);
  if(nDays<28||nDays>366){print('Use 28 to 366 days for this check');return;}
  while(from<until){var nxt=new Date(Date.UTC(from.getUTCFullYear(),from.getUTCMonth()+1,1));if(nxt>until)nxt=until;windows.push([from.toISOString().slice(0,10),nxt.toISOString().slice(0,10)]);from=nxt;}
  var placeholder=ee.Image.constant(0).rename('lst').toFloat().updateMask(ee.Image.constant(0)).setDefaultProjection('EPSG:32737',null,100);
  windows.forEach(function(w){var c=daily.filterDate(w[0],w[1]).merge(ee.ImageCollection.fromImages([placeholder])).cast({lst:'float'},['lst']);months.push(c.median().setDefaultProjection('EPSG:32737',null,100));});
  var mc=ee.ImageCollection.fromImages(months).cast({lst:'float'},['lst']);var required=Math.max(nDays<45?2:3,Math.ceil(windows.length*1.5));var supported=count.gte(required).and(mc.count().unmask(0).gte(Math.ceil(windows.length*.75))).and(land);
  if(nDays>=330){for(var q=0;q<4;q++){var qm=months.filter(function(_,j){return Math.floor((Number(windows[j][0].slice(5,7))-1)/3)===q;});supported=supported.and(qm.length?ee.ImageCollection.fromImages(qm).cast({lst:'float'},['lst']).count().unmask(0).gte(1):ee.Image.constant(0));}}
  var strict=mc.mean().updateMask(supported).clip(roi);var area=ee.Image.pixelArea();var summary=area.updateMask(land).rename('eligible_m2').addBands(area.updateMask(supported).rename('valid_m2')).addBands(strict.multiply(area).rename('weighted')).reduceRegion({reducer:ee.Reducer.sum(),geometry:roi,crs:'EPSG:32737',scale:100,maxPixels:1e8,tileScale:4});
  var monthAreas=ee.List(months.map(function(m){return area.updateMask(m.mask()).updateMask(land).reduceRegion({reducer:ee.Reducer.sum(),geometry:roi,scale:100,crs:'EPSG:32737',maxPixels:1e8,tileScale:4}).get('area');}));
  ee.Dictionary({summary:summary,monthAreas:monthAreas}).evaluate(function(obj,e){if(e){print('Strict reduction error',e);return;}var v=obj.summary,coverage=(v.valid_m2||0)/(v.eligible_m2||1),allMonths=obj.monthAreas.every(function(v){return v>0;});print('Strict coverage',coverage,'Monthly accepted land m2',obj.monthAreas,'Strict county LST (withheld if <60% or any whole month missing):',coverage>=.6&&allMonths?v.weighted/v.valid_m2:null);});
  Map.addLayer(strict,{min:25,max:50,palette:['31569d','65a9ce','a6c96c','f5e17b','f0a34e','d64c37','8a2347']},'Strict monthly LST');
  Map.addLayer(count,{min:0,max:20,palette:['444444','ffffaa','147d64']},'Unique valid dates');
  Map.addLayer(daily.median().clip(roi),{min:20,max:55,palette:['274eac','ffe08a','aa251e']},'Diagnostic median, not annual estimator');
  Map.addLayer(raw.select('ST_EMIS').count().clip(roi),{min:0,max:20},'Emissivity retrieval count',false);
  var first=ee.Image(raw.sort('system:time_start').first());
  print('First product ID',first.get('LANDSAT_PRODUCT_ID'));
  print('First scene strict LST min/max/mean',prep(first).reduceRegion({reducer:ee.Reducer.minMax().combine({reducer2:ee.Reducer.mean(),sharedInputs:true}),geometry:roi,crs:'EPSG:32737',scale:100,maxPixels:1e8}));
});
Map.addLayer(county.style({color:'222222',fillColor:'00000000'}),{},'County boundary');
