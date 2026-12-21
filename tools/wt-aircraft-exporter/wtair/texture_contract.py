"""Keep full-resolution sources separate from inexpensive viewport previews."""
from pathlib import Path
import struct


def dagor_dds(texture):
    """Correct the pinned decoder's raw mip sizing without changing its header.

    The shared legacy parser assumes DXT1 for numeric formats, truncating reversed
    raw mip chains. Keep this adaptation local to the new importer.
    """
    header=texture._DDSx__header
    raw_bpp={20:3,21:4,22:4,28:1,32:4,33:4,50:1,51:2}
    original=texture.getMipSize
    def mip_size(width,height,fmt):
        code=int.from_bytes(fmt,'little')
        if code in raw_bpp:return max(1,width)*max(1,height)*raw_bpp[code]
        return original(max(1,width),max(1,height),fmt)
    texture.getMipSize=mip_size
    try:data=bytearray(texture.getDDS())
    finally:del texture.getMipSize
    # The pinned parser calls the on-disk width `h` and height `w`. Its DDS
    # serializer cancels those swapped names correctly. DDS requires H then W.
    # Primary format: GaijinEntertainment/DagorEngine, sharedInclude/3d/ddsxTex.h.
    struct.pack_into('<II',data,12,header.w,header.h)
    return bytes(data)


def source_image(path):
    """Read legacy luminance DDS exported by Dagor as well as Pillow formats."""
    from PIL import Image
    path=Path(path)
    if path.suffix.lower()=='.dds':
        with path.open('rb') as stream:header=stream.read(128)
        if len(header)==128 and header[:4]==b'DDS ' and struct.unpack_from('<I',header,4)[0]==124:
            code=struct.unpack_from('<I',header,84)[0]
            # Legacy D3DFORMAT numeric FourCCs used by Dagor's DDS exporter.
            # Raw layout names describe on-disk little-endian component order.
            formats={20:('RGB','BGR',3),21:('RGBA','BGRA',4),22:('RGB','BGRX',4),
                     28:('L','L',1),32:('RGBA','RGBA',4),33:('RGB','RGBX',4),
                     50:('L','L',1),51:('LA','LA',2)}
            if code in formats:
                height,width,pitch=struct.unpack_from('<III',header,12)
                if not 0<width<=32768 or not 0<height<=32768:raise ValueError('Invalid DDS dimensions')
                mode,raw_mode,bytes_per_pixel=formats[code]
                flags=struct.unpack_from('<I',header,8)[0]
                stride=pitch if flags&8 else width*bytes_per_pixel
                if stride<width*bytes_per_pixel or stride>width*bytes_per_pixel+4096:
                    raise ValueError('Invalid DDS raw row pitch')
                with path.open('rb') as stream:
                    stream.seek(128);pixels=stream.read(stride*height)
                if len(pixels)!=stride*height:raise ValueError('Truncated DDS raw payload')
                image=Image.frombytes(mode,(width,height),pixels,'raw',raw_mode,stride,1)
                if code==28:
                    rgba=Image.new('RGBA',(width,height),(255,255,255,255));rgba.putalpha(image);image.close();image=rgba
                return image
    return Image.open(path)


def export_images(source, production, preview, preview_limit=2048):
    from PIL import Image
    production, preview = Path(production), Path(preview)
    if production.resolve() == preview.resolve():
        raise ValueError('Production and preview paths must differ')
    preview.parent.mkdir(parents=True, exist_ok=True)
    with source_image(source) as image:
        full = image.convert('RGBA')
        size = list(full.size)
        full.save(production)
        full.thumbnail((preview_limit, preview_limit))
        full.save(preview)
        preview_size = list(full.size)
    return dict(source_size=size, export_size=size, preview_size=preview_size)


def validate_cooked(texture, expected_size):
    actual = [texture['SizeX'], texture['SizeY']]
    if actual != expected_size:
        raise ValueError(f'Cook reduced texture resolution: {actual} != {expected_size}')
    if texture.get('Properties', {}).get('VirtualTextureStreaming'):
        vt = texture.get('VTData') or {}
        if vt.get('NumMips', 0) < 1 or not vt.get('Chunks'):
            raise ValueError('Virtual texture flag without cooked VT data')
    else:
        mips = texture.get('Mips')
        if not mips:
            raise ValueError('Missing cooked mip chain')
        if [mips[0]['SizeX'], mips[0]['SizeY']] != expected_size:
            raise ValueError('Source dimensions retained but highest cooked mip was stripped')
    return actual
