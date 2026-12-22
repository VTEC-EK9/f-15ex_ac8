"""Isolated descriptor reader; no model or texture payloads are required."""
import json
from pathlib import Path
import sys

from .wt_source import scoped_path, write_json
from .runtime import dependency
from . import decoder
from .oodle import OodleUnavailable


def main(job_path):
    job=json.loads(Path(job_path).read_text()); source=Path(job['source']); output=Path(job['output'])
    def extract(GameResDesc,*unused):
        result={}
        for domain,model in job['models'].items():
            desc=GameResDesc(str(scoped_path(source,model['descriptor'])));desc.loadDataBlock()
            materials=[]
            for kind,values in [('rigid',desc.getModelMaterials(model['resource'])),
                                ('skinned',desc.getSkinnedMaterials(model['resource']))]:
                for index,material in enumerate(values):
                    materials.append(dict(kind=kind,index=index,shader=material.cls,textures=material.textures,
                        shader_parameters=str(material.par),texture_slots=getattr(material,'_MaterialData__textureSlots',[])))
            result[domain]=dict(materials=materials,required_textures=sorted({
                n.lower().rstrip('*') for m in materials for n in m['textures'] if n}))
        write_json(output/'descriptors.json',result)
    decoder.main([str(source),str(dependency("oodle", required=False)),str(dependency("node")),str(output)],parser_source=dependency("parser"),resource_export=extract)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except OodleUnavailable as error:
        sys.exit(f"Error: {error}")
