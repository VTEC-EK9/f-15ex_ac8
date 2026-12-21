"""Discover WT aircraft from pinned resource headers, without downloading planes."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import re

from .wt_source import catalogue, digest, recover, write_json
from .definitions import Definitions, many
from .runtime import ROOT, dependency
from .yup import read_yup


HEADERS = ('content/base/res/grp_hdr.vromfs.bin',
           'content.hq/pkg_cockpits/res/grp_hdr.vromfs.bin')


def conditional_nodes(unit_data):
    """Include global default-hidden stores, not just individual preset toggles."""
    result=set()
    def visit(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key in ('ShowNodes','HideNodes','HideDmParts'):
                    result.update(many(item.get('node')))
                else:visit(item)
        elif isinstance(value,list):
            for item in value:visit(item)
    visit(unit_data.get('WeaponSlots',{}))
    if any(not isinstance(name,str) for name in result):raise ValueError('Invalid conditional source node')
    return result


def group_index(raw, length):
    if raw[:4] not in (b'GRP2',b'GRP3') or len(raw)<40:
        raise ValueError('Invalid WT group header')
    if struct.unpack_from('<I',raw,12)[0]+16!=length:
        raise ValueError('Resource header length disagrees with the pinned manifest')
    names,count=struct.unpack_from('<II',raw,16)
    entries,n=struct.unpack_from('<II',raw,32)
    if not 0<n<=count or entries+n*12>len(raw): raise ValueError('Truncated resource index')
    result={}
    for i in range(n):
        start=struct.unpack_from('<I',raw,names+i*4)[0]
        name=raw[start:raw.index(b'\0',start)].decode()
        type_id,offset,index,_=struct.unpack_from('<IIHH',raw,entries+i*12)
        if index!=i or name in result or not 0<offset<length: raise ValueError('Invalid resource identity')
        result[name]=dict(type_id=type_id,offset=offset)
    return result


def texture_index(raw, wanted):
    if raw[:4]!=b'DxP2': raise ValueError('Invalid texture header')
    count,length=struct.unpack_from('<II',raw,8)
    if len(raw)!=length+16 or length>16*1024**2 or count>200000:
        raise ValueError('Texture header is outside catalogue bounds')
    block=raw[16:]; names,n=struct.unpack_from('<II',block)
    headers=struct.unpack_from('<I',block,16)[0];records=struct.unpack_from('<I',block,32)[0]+12
    if n!=count or names+count*8>len(block) or headers+count*32>len(block):
        raise ValueError('Truncated texture catalogue')
    result=[]
    for i in range(count):
        offset=struct.unpack_from('<Q',block,names+i*8)[0]
        name=re.split(r'[*$?]',block[offset:block.index(b'\0',offset)].decode(),maxsplit=1)[0].lower()
        if name not in wanted:continue
        width,height=struct.unpack_from('<HH',block,headers+i*32+12)
        packed=struct.unpack_from('<I',block,headers+i*32+28)[0]
        result.append(dict(name=name,size=[width,height],packed_bytes=packed))
    return result


def prepare_profile(root, unit, local_roots=(), progress=lambda message:None):
    """Resolve exact source models and their highest-resolution texture packs."""
    root=Path(root).resolve(); catalog=json.loads((root/'catalog.json').read_text())
    if not re.fullmatch('[a-z0-9_]+',unit): raise ValueError('Invalid WT aircraft resource')
    record=next((r for r in catalog['aircraft'] if r['unit']==unit),None)
    if not record: raise ValueError('Aircraft is not in this pinned resource catalogue')
    if len(record['exterior'])!=1 or len(record['cockpit'])!=1:
        raise ValueError('Multiple source variants need an explicit resource choice')
    pin=dict(source=catalog['source'],models={}); source=root/'source'
    models={domain:dict(resource=unit if domain=='exterior' else record['cockpit_resource'],
        pack=record[domain][0]['pack'],descriptor=('content/base/res/dynModelDesc.bin' if domain=='exterior'
        else 'content.hq/pkg_cockpits/res/dynModelDesc.bin'),textures=[]) for domain in ('exterior','cockpit')}
    raw,rows=catalogue(pin,Path(catalog['manifest']),Path(catalog['manifest']),
        [m['descriptor'] for m in models.values()]+['aces.vromfs.bin'])
    recover(pin,rows,source,[Path(p) for p in local_roots])
    definitions=Definitions(root/'config/aces.vromfs.bin_u',source/'aces.vromfs.bin',
        dependency('extractor'))
    unit_data=definitions.read('gamedata/flightmodels/'+unit+'.blk')
    if unit_data.get('model')!=unit:
        raise ValueError('Selected resource differs from the unit model; an explicit variant is required')
    controlled_nodes=conditional_nodes(unit_data)
    files={'/'.join(p.decode() for p in x[b'path']):x for x in read_yup(raw)[b'info'][b'files']}
    out=root/'selections'/unit;out.mkdir(parents=True,exist_ok=True)
    job=out/'descriptor-job.json'; write_json(job,dict(source=str(source),output=str(out),models=models))
    progress('Reading source material dependencies')
    with (out/'descriptor.log').open('w') as log:
        subprocess.run([sys.executable,'-B','-m','wtair.wt_descriptors',str(job)],
                       cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
    metadata=json.loads((out/'descriptors.json').read_text()); wanted=set().union(
        *(set(d['required_textures']) for d in metadata.values()))
    headers=[('content/base/res/grp_hdr.vromfs.bin',None),
        ('content.hq/hq_tex/res/grp_hdr.vromfs.bin','hq_tex_aircrafts/'),
        ('content.hq/uhq_aircraft/res/grp_hdr.vromfs.bin',None),
        ('content.hq/pkg_cockpits/res/grp_hdr.vromfs.bin',None)]
    _,rows=catalogue(pin,Path(catalog['manifest']),Path(catalog['manifest']),[p for p,_ in headers])
    recover(pin,rows,source,[Path(p) for p in local_roots])
    extractor=dependency('extractor'); candidates={}
    for index,(header,folder) in enumerate(headers):
        progress('Resolving texture catalogue '+str(index+1)+'/'+str(len(headers)))
        dest=root/'texture-index'/str(index); dest.mkdir(parents=True,exist_ok=True)
        archive=source/header;unpacked=dest/(archive.name+'_u');receipt_path=dest/'receipt.json'
        inputs=dict(archive=digest(archive),extractor=digest(extractor),folder=folder)
        if receipt_path.exists():
            receipt=json.loads(receipt_path.read_text())
            if receipt['inputs']!=inputs or any(digest(dest/p)!=sha for p,sha in receipt['files'].items()):
                raise ValueError('Texture catalogue cache changed')
        else:
            command=[str(extractor),'unpack_vromf','-i',str(archive),'-o',str(dest),'--no_dump_nm']
            if folder:command+=['--folder',folder]
            subprocess.run(command,check=True,capture_output=True,timeout=120)
            write_json(receipt_path,dict(inputs=inputs,files={p.relative_to(dest).as_posix():digest(p)
                for p in unpacked.rglob('*') if p.is_file()}))
        for path in unpacked.rglob('*.dxp.bincache.bin'):
            package=header.rsplit('/',1)[0]+'/'+path.relative_to(unpacked).as_posix().removesuffix('cache.bin')
            if package not in files:continue
            for item in texture_index(path.read_bytes(),wanted):
                if item['name'] not in wanted or item['packed_bytes']<=0: continue
                candidates.setdefault(item['name'],[]).append(dict(pack=package,dimensions=item['size'],
                    pixels=item['size'][0]*item['size'][1],bytes=files[package][b'length']))
    missing=sorted(wanted-candidates.keys())
    # Missing render-target/procedural textures remain explicit material tasks.
    selected={name:sorted(values,key=lambda x:(-x['pixels'],x['bytes'],x['pack']))[0]
              for name,values in candidates.items()}
    for domain,model in models.items():
        picks=[selected[n] for n in metadata[domain]['required_textures'] if n in selected]
        model['textures']=list(dict.fromkeys(r['pack'] for r in sorted(picks,key=lambda x:-x['pixels'])))
        model['texture_dimensions']={n:selected[n]['dimensions'] for n in metadata[domain]['required_textures'] if n in selected}
    identity='WT'+''.join(p.capitalize() for p in unit.split('_'))
    exclusion=r'^(?:'+('|'.join(re.escape(n) for n in sorted(controlled_nodes)))+r')$' if controlled_nodes else r'(?!)'
    profile=dict(schema_version=1,id=unit.replace('_','-'),unit=unit,label=record['label'],source=catalog['source'],
        models=models,preview=dict(cockpit_keep_shared=['cockpit','blister1'],exterior_exclude=exclusion),
        target=dict(namespace='/Game/WTImport/'+identity,bundle=identity+'_Assets_P',scope='assets_only'),
        discovery=dict(catalog_sha256=digest(root/'catalog.json'),missing_source_textures=missing,
                       textures=selected,flight_model_checked=True,conditional_store_nodes=sorted(controlled_nodes)))
    write_json(out/'profile.json',profile)
    return dict(profile=profile,path=str(out/'profile.json'),missing_source_textures=missing)


def refresh(root, seed_profile, local_roots=(), progress=lambda message:None):
    root=Path(root).resolve(); root.mkdir(parents=True,exist_ok=True)
    source=root/'source'; source.mkdir(exist_ok=True)
    pin={**seed_profile,'models':{}}
    manifest=source/(pin['source']['version']+'.yup')
    raw,selected=catalogue(pin,None,manifest,HEADERS)
    if not manifest.exists(): manifest.write_bytes(raw)
    recover(pin,selected,source,[Path(p) for p in local_roots])
    files={'/'.join(p.decode() for p in x[b'path']):x for x in read_yup(raw)[b'info'][b'files']}
    extractor=dependency('extractor'); models={}; receipts=[]
    for number,header in enumerate(HEADERS):
        progress('Indexing '+('airframes' if number==0 else 'HQ cockpits'))
        folder='aircrafts/' if number==0 else 'pkg_cockpits_aircrafts/'
        out=root/('airframes' if number==0 else 'cockpits'); out.mkdir(exist_ok=True)
        cache=out/'receipt.json'; archive=source/header
        expected=dict(archive=digest(archive),extractor=digest(extractor),folder=folder)
        unpacked=out/(archive.name+'_u')
        if cache.exists():
            receipt=json.loads(cache.read_text())
            if receipt['inputs']!=expected or any(digest(out/p)!=sha for p,sha in receipt['files'].items()):
                raise ValueError('Resource catalogue cache changed; select a fresh catalogue directory')
        else:
            subprocess.run([str(extractor),'unpack_vromf','-i',str(archive),'-o',str(out),
                '--no_dump_nm','--folder',folder],check=True,capture_output=True,timeout=120)
            write_json(cache,dict(inputs=expected,files={p.relative_to(out).as_posix():digest(p)
                for p in unpacked.rglob('*') if p.is_file()}))
        header_records={}
        for path in sorted(unpacked.rglob('*.grpcache.bin')):
            package=header.rsplit('/',1)[0]+'/'+path.relative_to(unpacked).as_posix().replace('.grpcache.bin','.grp')
            if package not in files: continue
            entries=group_index(path.read_bytes(),files[package][b'length'])
            for name,entry in entries.items():
                if entry['type_id']!=0xb4b7d9c4 or name+'_skeleton' not in entries: continue
                header_records.setdefault(name,[]).append(dict(pack=package,bytes=files[package][b'length'],
                    has_motion=name+'_anim' in entries and name+'_animtree' in entries,
                    header=str(path),header_sha256=digest(path)))
        models['exterior' if number==0 else 'cockpit']=header_records
        receipts.append(dict(header=header,sha256=digest(archive),models=len(header_records)))
    aircraft=[]
    for name,resources in sorted(models['exterior'].items()):
        cockpit=models['cockpit'].get(name+'_cockpit',[])
        if not cockpit: continue
        aircraft.append(dict(unit=name,label=name.replace('_',' ').upper(),exterior=resources,
            cockpit=cockpit,cockpit_resource=name+'_cockpit',
            source_export_available=all(r['has_motion'] for r in resources+cockpit),
            gameplay_support='Requires full aircraft authoring and validation'))
    result=dict(schema_version=1,source=pin['source'],aircraft=aircraft,headers=receipts,
                resources=models,manifest=str(manifest),manifest_sha256=digest(manifest))
    write_json(root/'catalog.json',result)
    return result
