// Repaint the existing map to preserve the camera and loaded tiles.
function followMapTheme(map) {
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const day = {
    land:'#f7f1fa', blocks:'#eee5f5', building:'#dfd3eb', edge:'#d6c6e5',
    park:'#bcebdc', water:'#85dce6', road:'#ffffff', main:'#ffb081',
    motorway:'#ff759d', border:'#d5c4de', detail:'#baabc9', text:'#442a61'
  };
  const night = {
    land:'#19152f', blocks:'#261d43', building:'#39295a', edge:'#493569',
    park:'#16454e', water:'#0c314b', road:'#66598c', main:'#fd997e',
    motorway:'#ff579e', border:'#412b60', detail:'#51406f', text:'#fff0fb'
  };
  function paint() {
    const c = preference.matches ? night : day;
    for (const {id,type,layout} of map.getStyle().layers) {
      const set = (key,value) => map.setPaintProperty(id,key,value);
      if (type === 'background') set('background-color',c.land);
      if (type === 'fill') {
        const color = id === 'building' ? c.building : id === 'water' ? c.water :
          /park|wood/.test(id) ? c.park : id.includes('pier') ? c.road : c.blocks;
        set('fill-color',color);
        if (id === 'building') set('fill-outline-color',c.edge);
      }
      if (type === 'line') {
        const color = id === 'waterway' ? c.water : id.includes('casing') ? c.border :
          /railway|boundary|path|subtle/.test(id) ? c.detail :
          id.includes('motorway') ? c.motorway : id.includes('major') ? c.main : c.road;
        set('line-color',color);
      }
      if (type === 'symbol' && layout?.['text-field']) {
        set('text-color',id.includes('shield') ? '#442a61' : c.text);
        set('text-halo-color',c.land);
      }
    }
  }
  map.once('style.load', () => {
    paint();
    preference.addEventListener('change',paint);
  });
  map.once('remove', () => preference.removeEventListener('change',paint));
}
