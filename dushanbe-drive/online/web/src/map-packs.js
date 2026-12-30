// Only the installer deals with the transport layout. Readers still see
// exactly the original city.bin and map_tj/*.bin byte streams.
export class MapPacks {
  constructor(catalog,files,url) {
    if(catalog?.version!==1 || !Array.isArray(catalog.packs))throw Error('catalog version');
    this.sources=new Map();
    this.parts=new Map();
    this.ready=new Set();
    for(const [path,entries] of catalog.packs) {
      if(!/^packs\/[\w-]+\.bin$/.test(path) || !files[path] || this.parts.has(path) || !entries.length)
        throw Error('invalid map pack');
      const pack={path,url:url(path),size:0};
      this.parts.set(path,pack);
      for(const [source,tag,offset,length] of entries) {
        if(!/^map(?:_\w+)?\/[\w-]+\.bin$/.test(source) || !files[source] || files[source][0]!==tag ||
          !Number.isSafeInteger(length) || length<=0)throw Error('invalid map source');
        if(!this.sources.has(source))this.sources.set(source,{size:0,parts:[]});
        const file=this.sources.get(source);
        if(file.size!==offset)throw Error('map segment order');
        file.parts.push({pack,at:pack.size,length});
        file.size+=length;
        pack.size+=length;
      }
      if(pack.size>4*1024*1024 || pack.size>files[path][1])throw Error('invalid pack size');
    }
    for(const [key,file] of this.sources)
      if(file.size!==files[key][1])throw Error('incomplete map catalog');
  }

  // Reuse every original file saved by an older release. Otherwise count only
  // fully committed pieces. Several small tiles share a single transfer.
  plan(source,saved,p,tasks) {
    const file=this.sources.get(source);
    if(!file || file.parts.some(({pack})=>pack.missing && !saved.has(pack.url)))return false;
    const remaining={n:0};
    for(const {pack,length} of file.parts) {
      if(saved.has(pack.url)) {p[0]+=length;continue;}
      if(!tasks.has(pack.path))tasks.set(pack.path,{...pack,items:[],bytes:0});
      const task=tasks.get(pack.path);
      remaining.n++;
      task.items.push(remaining);
      task.bytes+=length;
    }
    if(remaining.n===0) {
      p[2]++;
      this.ready.add(source);
    } else this.ready.delete(source);
    return true;
  }

  // Keep at most one compressed segment in flight while decoding a city.
  // Large cities no longer need a second, uncompressed copy in Cache Storage.
  open(source,cache,signal,read) {
    const {parts}=this.sources.get(source);
    let index=0;
    const stream=new ReadableStream({
      pull:async controller=>{
        if(signal?.aborted)throw new DOMException('Aborted','AbortError');
        const {pack,at,length}=parts[index++];
        const bytes=await read(cache,pack);
        if(signal?.aborted)throw new DOMException('Aborted','AbortError');
        controller.enqueue(new Uint8Array(bytes,at,length));
        if(index===parts.length)controller.close();
      }
    });
    const reader=stream.pipeThrough(new DecompressionStream('gzip')).getReader();
    // A browser can evict storage while the game is open. Let the ordinary
    // map loader retry against the canonical URL on any read/decoder error.
    const ready=this.ready;
    return new Response(new ReadableStream({
      async pull(controller) {
        try {
          const {value,done}=await reader.read();
          if(done)controller.close();else controller.enqueue(value);
        } catch(e) {
          if(!signal?.aborted)ready.delete(source);
          controller.error(e);
        }
      },
      cancel:reason=>reader.cancel(reason)
    }),{headers:{'Content-Type':'application/octet-stream'}});
  }
}
