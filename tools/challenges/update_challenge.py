"""Stage replacement OVAs, rebuild an existing challenge and retire its old images."""
from pathlib import Path
from uuid import uuid4

from heist.platform.challenges.definition import definition
from heist.platform.challenges.yaml_definition import MAX_BYTES, parse_yaml

from .client import BrowserAPIError, artifact_name, request
from .upload_ova_file import upload_ova_file


def update_challenge(session, identifier, yaml_path, *, upload_ovas=True):
    import yaml

    with Path(yaml_path).open('rb') as stream:
        source = stream.read(MAX_BYTES + 1)
    if len(source) > MAX_BYTES:
        raise ValueError('YAML file must be at most 256 KiB')
    source = source.decode('utf-8')
    candidate = parse_yaml(source)
    settings = yaml.safe_load(source)['ctf']

    path = f'/api/admin/challenges/{identifier}'
    response = request(session, 'GET', path+'/configuration')
    current = response['data']
    if current['retired']:
        raise ValueError('Restore the challenge before updating it')
    if current['instances']:
        raise ValueError(f"Challenge {identifier} has {current['instances']} instances. Set its pool target to zero "
                         'and let the instances finish before updating.')
    previous = current['definition']
    if 'is_active' not in settings:
        candidate['isActive'] = previous['isActive']
    machine_ids = {row['name']: row['id'] for row in previous['vms']}
    if {vm['name'].strip() for vm in candidate['vms']} != machine_ids.keys():
        raise ValueError('Keep the existing VM names when updating a challenge')

    available = {item['display_name']: item for item in response['ovas']}
    uploads = {}
    for vm in candidate['vms']:
        vm['id'] = machine_ids[vm['name'].strip()]
        spec = settings['vms'][vm['name']]
        name = vm['ova_name']
        if upload_ovas and spec.get('ova_path'):
            name = artifact_name(name)
            if not isinstance(spec['ova_path'], str):
                raise ValueError(f'OVA path for {vm["name"]} must be text')
            local = Path(yaml_path).parent / spec['ova_path']
            guest_os = spec.get('guest_os', 'linux')
            if local.is_symlink() or not local.is_file() or local.stat().st_size == 0:
                raise ValueError(f'Use a nonempty regular OVA file for {vm["name"]}: {local}')
            if guest_os not in ('linux', 'windows'):
                raise ValueError(f'Declare linux or windows for {vm["name"]}')
            if name in uploads and uploads[name][:2] != (local, guest_os):
                raise ValueError(f'VMs sharing {name} must use the same path and guest OS')
            if name not in uploads:
                staged = f'{Path(name).stem[:158]}-{uuid4().hex}'
                uploads[name] = local, guest_os, staged
                available[staged] = {'id': -len(uploads), 'display_name': staged, 'guest_os': guest_os}
            vm['ova_name'] = uploads[name][2]
        elif isinstance(name, str) and name not in available:
            suffix = Path(name).suffix.lower()
            alternate = name[:-4] if suffix == '.ova' else name+'.ova'
            if alternate in available:
                vm['ova_name'] = alternate

    flag_ids = {row['flag']: row['id'] for row in previous['flags']}
    validated = definition(candidate, available.values())
    for raw, flag in zip(candidate['flags'], validated['flags']):
        raw['id'] = flag_ids.get(flag['flag'])

    for local, guest_os, staged in uploads.values():
        print(f'Uploading {local} as {staged}.ova', flush=True)
        artifact_id = upload_ova_file(local, session, target_filename=staged+'.ova', guest_os=guest_os, prints=True)
        print(f'Image {artifact_id} is ready', flush=True)

    print(f'Rebuilding challenge {identifier}', flush=True)
    result = request(session, 'POST', path+'/rebuild', timeout=(10, 1900), json={
        'expected': current['fingerprint'], 'definition': candidate,
    })['data']
    obsolete = result.get('obsolete_artifact_ids')
    if (result.get('template_id') != identifier or result.get('availability') not in ('active', 'paused')
            or not isinstance(obsolete, list)
            or any(type(item) is not int or item <= 0 for item in obsolete)):
        raise RuntimeError('Challenge rebuild was not confirmed. Inspect its job before retiring images.')

    print(f'Challenge {identifier} updated ({result["availability"]})', flush=True)
    pending = []
    for artifact_id in obsolete:
        try:
            request(session, 'DELETE', f'/api/admin/artifacts/{artifact_id}', timeout=(10, 130))
        except BrowserAPIError as error:
            if error.status == 409 and error.message == 'Image is still required by an exercise':
                print(f'Kept shared image {artifact_id}')
                continue
            pending.append(artifact_id)
            print(f'Image {artifact_id}: {error}')
        except (OSError, RuntimeError) as error:
            pending.append(artifact_id)
            print(f'Image {artifact_id}: {error}')
        else:
            print(f'Retired old image {artifact_id}')
    if pending:
        raise RuntimeError(f'Challenge {identifier} was updated. Check retirement of images {pending} in heiST.')
