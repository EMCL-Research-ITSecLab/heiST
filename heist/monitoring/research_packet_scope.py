"""Restrict research packets to known addresses on an attempt's isolated networks."""
import ipaddress
import os
import select
import subprocess


def packet_scope(connection, attempt, instance, source):
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT * FROM api.research_packet_scope(%s,%s,%s)', (attempt, instance, source))
        result = cursor.fetchone()
    if not result:
        raise PermissionError('Missing research packet endpoint snapshot')
    local, lab = (frozenset(ipaddress.ip_address(value) for value in addresses) for addresses in result)
    if not local or not local <= lab or len(lab) > 256:
        raise PermissionError('Invalid research packet endpoint snapshot')
    return local, lab


def _pairs(local, lab, source, destination, join):
    return '(' + join[0].join([
        '(' + source(local) + join[1] + destination(lab) + ')',
        '(' + source(lab) + join[1] + destination(local) + ')',
    ]) + ')'


def capture_filter(scope):
    terms = []
    for version, protocol in ((4, 'ip'), (4, 'arp'), (6, 'ip6')):
        local, lab = [sorted(address for address in addresses if address.version == version)
                      for addresses in scope]
        if local:
            def match(direction, addresses):
                return '(' + ' or '.join(f'{protocol} {direction} host {address}' for address in addresses) + ')'

            terms.append(_pairs(local, lab, lambda values: match('src', values),
                                lambda values: match('dst', values), (' or ', ' and ')))
    if not terms:
        raise PermissionError('No attributable research packets')
    return ' or '.join(terms)


def verify_internal_packets(path, scope):
    terms = []
    for version, ether, src, dst in (
        (4, '0x0800', 'ip.src#1', 'ip.dst#1'),
        (4, '0x0806', 'arp.src.proto_ipv4#1', 'arp.dst.proto_ipv4#1'),
        (6, '0x86dd', 'ipv6.src#1', 'ipv6.dst#1'),
    ):
        local, lab = [sorted(address for address in addresses if address.version == version)
                      for addresses in scope]
        if local:
            def match(field, addresses):
                return f"{field} in {{ {','.join(map(str, addresses))} }}"

            pairs = _pairs(local, lab, lambda values: match(src, values),
                           lambda values: match(dst, values), (' || ', ' && '))
            terms.append(f'(eth.type#1 == {ether} && {pairs})')
    if not terms:
        raise PermissionError('No attributable research packets')
    excluded = '!(' + ' || '.join(terms) + ')'
    # Stop on the first excluded frame and never emit frame contents.
    with subprocess.Popen(
        ['tshark', '-l', '-n', '-r', str(path), '-Y', excluded, '-T', 'fields', '-e', 'frame.number'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={**os.environ, 'LC_ALL': 'C', 'WIRESHARK_CONFIG_DIR': str(path.parent)},
    ) as decoder:
        try:
            if not select.select([decoder.stdout], [], [], 25)[0]:
                raise TimeoutError('Packet scope verification timed out')
            if decoder.stdout.read(1):
                raise PermissionError('Packet recording contains traffic outside its assigned guest endpoints')
            if decoder.wait(timeout=2):
                raise ValueError('Packet scope verification failed')
        finally:
            if decoder.poll() is None:
                decoder.kill()
