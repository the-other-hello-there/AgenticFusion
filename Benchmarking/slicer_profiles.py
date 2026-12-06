"""Read only selected slicer presets; copy resolved settings, never account data."""
import hashlib
import json
import os
from pathlib import Path


# Share the runtime resolver; every invocation reads the current selected installation.
import importlib.util
_shared = Path(__file__).resolve().parents[1] / 'AgenticFusionTemplate/.agents/skills/orca-slice/scripts/profiles.py'
_spec = importlib.util.spec_from_file_location('current_device_profiles', _shared)
_profiles = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_profiles)
read_snapshot = _profiles.read_snapshot


def read_object(path):
    return read_snapshot(path)[0]


def configuration_locations(app):
    name=(app.get('name','')+' '+app.get('executable','')).casefold()
    product='Snapmaker_Orca' if 'snapmaker' in name else 'BambuStudio' if 'bambu' in name else 'OrcaSlicer'
    roaming=os.environ.get('APPDATA')
    roots=[Path(roaming)/product] if roaming else []
    if app.get('app_id') and os.environ.get('LOCALAPPDATA'):
        package=app['app_id'].split('!')[0]
        family=package if '__' not in package else package
        packages=Path(os.environ.get('LOCALAPPDATA',''))/'Packages'
        roots += [path/'LocalCache/Roaming'/product for path in packages.glob(product+'*') if path.is_dir()]
        # Package family names need not equal the display name. Exact app-id
        # prefix matching is accepted; no arbitrary account folders are read.
        roots += [path/'LocalCache/Roaming'/product for path in packages.glob(family+'*') if path.is_dir()]
    return product,list(dict.fromkeys(root.resolve() for root in roots))


def configured_profiles(app, generic):
    product,roots=configuration_locations(app)
    configurations=[root/(product+'.conf') for root in roots if (root/(product+'.conf')).is_file()]
    if len(configurations)>1:
        # A Store redirect can coexist with a stale desktop installation. Do
        # not guess which contains the selected executable's current settings.
        raise ValueError('Multiple configuration roots match this slicer; choose an explicit profile recipe.')
    selected={};config_hash=None
    if configurations:
        config,config_hash=read_snapshot(configurations[0]);selected=config.get('presets',{})
        if not isinstance(selected,dict):raise ValueError('Malformed selected slicer presets.')
        if any(value not in (None,'') and not isinstance(value,str) for key,value in selected.items()
               if key in {'machine','printer','process','print'}):
            raise ValueError('Malformed configured printer/process selection.')
    names=[selected.get('machine') or selected.get('printer'),selected.get('process') or selected.get('print'),None]
    filaments=selected.get('filaments') or selected.get('filament')
    if isinstance(filaments,list):
        if filaments:names[2]=filaments[0]
    elif isinstance(filaments,str):names[2]=filaments
    elif filaments is not None:raise ValueError('Malformed configured filament selection.')
    if any(name is not None and not isinstance(name,str) for name in names):
        raise ValueError('Ambiguous configured printer/process/filament selection.')
    resources=Path(app['executable']).parent/'resources/profiles'
    search=[(resources,0)]
    for root in roots:search += [(root/'system',1),(root/'user',2)]
    resolver = _profiles.Resolver(search)
    def resolve(kind, name):
        return resolver.resolve(kind, name)
    profiles=[];fallback=[]
    for kind,name,default in zip(('machine','process','filament'),names,generic):
        if name:
            profiles.append(resolve(kind,name))
        else:
            profiles.append(dict(default));fallback.append(kind)
    resolver.verify_sources()
    if configurations and read_snapshot(configurations[0])[1] != config_hash:
        raise ValueError('Native selection changed during preparation; resolve the current job again.')
    dependencies = list(resolver.dependencies.values())
    return profiles,{'configuration':str(configurations[0]) if configurations else None,'configuration_sha256':config_hash,
        'selected_names':dict(zip(('machine','process','filament'),names)),
        'generic_fallback_components':fallback,'native_dependencies':dependencies,
        'material_slot':1,'scope':'Selected configured presets; missing components use a labeled generic fixture. No claim of owned hardware, calibration or print readiness.'}
