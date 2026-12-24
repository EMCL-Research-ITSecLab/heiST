"""Pin Wazuh enrollment on the trusted platform before making a lab available."""
from heist.infrastructure.monitoring.wazuh import Wazuh


def client(settings):
    return Wazuh(settings['MONITORING_HOST'], settings.get('WAZUH_API_PORT', '55000'),
                 settings['WAZUH_API_USER'], settings['WAZUH_API_PASSWORD'],
                 certificate=settings.get('WAZUH_CA_CERTIFICATE_FILE') or True,
                 pinned_certificate=settings.get('WAZUH_PINNED_CERTIFICATE_FILE'))


def remember(connection, machines, settings):
    from psycopg2 import Error as DatabaseError

    # Research availability must not block a student's lab. An absent binding
    # fails closed in the collector, where it is visible as a coverage gap.
    manager = None
    try:
        manager = client(settings)
        headers = manager.authentication()
        for machine in sorted(machines):
            registration = manager.registration(machine, headers=headers)
            if registration:
                with connection.cursor() as cursor:
                    cursor.execute('''INSERT INTO public.research_host_enrollment(machine_id,agent_id,registered_at)
                        VALUES (%s,%s,%s) ON CONFLICT (machine_id) DO NOTHING''', (machine, *registration))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, DatabaseError):
        print('Research host enrollment could not be verified', flush=True)
    finally:
        if manager is not None:
            manager.close()
