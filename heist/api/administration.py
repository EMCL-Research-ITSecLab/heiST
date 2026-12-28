"""Fixed internal administrator routes; no arbitrary commands or SQL are exposed."""
from flask import Blueprint, current_app, request
from heist.platform.administration import AdminError
from heist.platform.jobs.journal import Journal, RecoveryRequired, RejectedOperation


def blueprint(factory):
    routes=Blueprint('platform_administration',__name__)

    def value():
        data=request.get_json(silent=True)
        if not isinstance(data,dict):raise AdminError('JSON object required',400)
        return data

    def identifier(item):
        if type(item) is not int or not 0<item<2**63:raise AdminError('Positive integer required',400)
        return item

    def run(function):
        try:return {'success':True,'data':function(factory(),value())}
        except ValueError:return {'success':False,'message':'Invalid administrator request'},400
        except AdminError as error:return {'success':False,'message':str(error)},error.status
        except (RecoveryRequired,RejectedOperation,BlockingIOError):
            return {'success':False,'message':'An operation requires reconciliation; inspect before retrying'},409
        except Exception as error:
            current_app.logger.error('Administrator operation failed: %s',type(error).__name__)
            return {'success':False,'message':'Administrator operation unavailable; inspect its journal before retrying'},503

    def page(data):
        p=identifier(data.get('page',1))
        if p>10000:raise AdminError('Page is out of range',400)
        return p

    def fingerprint(data):
        import re
        value=data.get('expected')
        if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{64}',value):raise AdminError('Review the action before confirming',400)
        return value

    @routes.route('/admin/settings/installation', methods=['GET', 'PUT'])
    def installer_settings():
        from heist.installer.settings_draft import DraftConflict, DraftValidation, InstallerDraft

        def manage(service, data):
            actor = identifier(data.get('actor_id'))
            draft = InstallerDraft(current_app.config['INSTALLER_SETTINGS_SOURCE'],
                                   current_app.config['INSTALLER_SETTINGS_DRAFT'])
            with service.database(actor) as db:
                if request.method == 'GET':
                    return draft.describe()
                with db.cursor() as cursor:
                    cursor.execute('SELECT is_admin FROM public.users WHERE id=%s FOR SHARE', (actor,))
                    if cursor.fetchone() != (True,):
                        raise AdminError('Administrator access required', 403)
                try:
                    return draft.save(actor, data.get('revision'), data.get('changes'))
                except DraftConflict as error:
                    raise AdminError(str(error), 409) from None
                except DraftValidation as error:
                    raise AdminError(str(error), 400) from None

        return run(manage)

    @routes.get('/admin/overview')
    def overview():return run(lambda service,data:service.overview(identifier(data.get('actor_id'))))

    @routes.get('/admin/audit')
    def audit():return run(lambda service,data:service.audit(identifier(data.get('actor_id')),page(data)))

    @routes.get('/admin/maintenance')
    def maintenance():return run(lambda service,data:service.maintenance(identifier(data.get('actor_id'))))

    @routes.get('/admin/pools/details')
    def pool_details():
        return run(lambda service,data:service.pool_policy(identifier(data.get('actor_id')),identifier(data.get('template_id'))))

    @routes.get('/admin/challenges/configuration')
    def configuration():
        return run(lambda service,data:service.exercise_definition(identifier(data.get('actor_id')),identifier(data.get('template_id'))))

    @routes.post('/admin/challenges/configuration')
    @routes.post('/admin/challenges/rebuild')
    def change_configuration():
        return run(lambda service,data:service.update_exercise_definition(identifier(data.get('actor_id')),identifier(data.get('template_id')),
            data.get('definition'),fingerprint(data),rebuild=request.path.endswith('/rebuild'),
            request_id=Journal.request_id(request.headers.get('Idempotency-Key'))))

    @routes.post('/admin/pools/manage')
    def pool():
        return run(lambda service,data:service.set_pool(identifier(data.get('actor_id')),identifier(data.get('template_id')),data.get('size'),data.get('enabled'),
            data.get('expected_revision'),request_id=Journal.request_id(request.headers.get('Idempotency-Key'))))

    @routes.get('/admin/jobs/history')
    def history():
        def load(service,data):
            scope=data.get('scope')
            if scope not in ('user','template','pool','artifact','instance'):raise AdminError('Unknown operation scope',400)
            return service.job_history(identifier(data.get('actor_id')),scope,identifier(data.get('resource')))
        return run(load)

    @routes.post('/admin/jobs/cancel')
    def cancel_job():
        from heist.platform.jobs.administrator import AdministratorQueue
        return run(lambda service,data:AdministratorQueue(service).cancel(identifier(data.get('actor_id')),data.get('job_id')))

    @routes.post('/admin/jobs/reconcile')
    def reconcile():
        return run(lambda service,data:service.reconcile_operation(identifier(data.get('actor_id')),data.get('scope'),
            identifier(data.get('resource')),data.get('job_id'),data.get('reason'),data.get('confirmation')))

    @routes.post('/admin/jobs/resolve')
    def resolve_job():
        from heist.platform.jobs.administrator import AdministratorQueue
        return run(lambda service,data:AdministratorQueue(service).resolve(identifier(data.get('actor_id')),data.get('job_id'),data.get('reason'),data.get('confirmation')))

    @routes.get('/admin/users')
    def users():
        def load(service,data):
            search=data.get('search','')
            if not isinstance(search,str) or len(search)>100:raise AdminError('Search is too long',400)
            sort=data.get('sort','user')
            order=data.get('order','asc')
            role=data.get('role','all')
            if not isinstance(sort,str) or not isinstance(order,str) or sort not in ('user','role','sessions','instance','last_login') or order not in ('asc','desc'):
                raise AdminError('Invalid user sort',400)
            if role not in ('all','admin','student'):raise AdminError('Invalid user role',400)
            return service.users(identifier(data.get('actor_id')),search,page(data),role=role,sort=sort,order=order)
        return run(load)

    @routes.post('/admin/users/manage')
    def manage_user():
        def change(service,data):
            confirmation=data.get('confirmation')
            if not isinstance(confirmation,str) or len(confirmation)>20:raise AdminError('Type the username to confirm',400)
            return service.change_user(identifier(data.get('actor_id')),identifier(data.get('user_id')),
                data.get('action'),confirmation,password=data.get('password'),administrator=data.get('administrator'),
                request_id=Journal.request_id(request.headers.get('Idempotency-Key')))
        return run(change)

    @routes.get('/admin/jobs')
    def jobs():
        def load(service,data):
            state=data.get('state','all')
            if state not in ('all','QUEUED','RUNNING','NEEDS_REVIEW','SUCCEEDED','REJECTED','RESOLVED','UNAVAILABLE','CANCELLED'):
                raise AdminError('Unknown operation state',400)
            return service.jobs(identifier(data.get('actor_id')),page(data),state)
        return run(load)

    @routes.get('/admin/instances')
    def instances():return run(lambda service,data:service.instances(identifier(data.get('actor_id')),page(data),data.get('search',''),data.get('state','all'),
                                                               identifier(data['template_id']) if 'template_id' in data else None,
                                                               sort=data.get('sort','instance'),order=data.get('order','asc')))

    @routes.get('/admin/instances/preview')
    def preview():return run(lambda service,data:service.preview(identifier(data.get('actor_id')),identifier(data.get('instance_id')),data.get('action'),
                                                             identifier(data['machine_id']) if 'machine_id' in data else None))

    @routes.post('/admin/instances/machines/manage')
    def manage_machine():
        from heist.platform.jobs.administrator import AdministratorQueue
        from heist.runtime import cleanup_is_complete
        if not cleanup_is_complete(current_app.config['CLEANUP_FILE']):return {'success':False,'message':'Startup cleanup requires reconciliation'},503
        return run(lambda service,data:AdministratorQueue(service).enqueue(identifier(data.get('actor_id')),identifier(data.get('instance_id')),
            data.get('action'),fingerprint(data),identifier(data.get('machine_id')),request_id=Journal.request_id(request.headers.get('Idempotency-Key'))))

    @routes.get('/admin/monitoring/activity')
    def activity():
        return run(lambda service,data:service.activity(identifier(data.get('actor_id')),
                   identifier(data['instance_id']) if 'instance_id' in data else None))

    @routes.get('/admin/instances/details')
    def instance():return run(lambda service,data:service.instance(identifier(data.get('actor_id')),identifier(data.get('instance_id'))))

    @routes.post('/admin/instances/manage')
    def manage_instance():
        from heist.platform.jobs.administrator import AdministratorQueue
        from heist.runtime import cleanup_is_complete
        data=request.get_json(silent=True)
        if isinstance(data,dict) and data.get('action')=='rebuild' and not cleanup_is_complete(current_app.config['CLEANUP_FILE']):
            return {'success':False,'message':'Startup cleanup requires reconciliation before rebuilding'},503
        return run(lambda service,data:AdministratorQueue(service).enqueue(identifier(data.get('actor_id')),identifier(data.get('instance_id')),
            data.get('action'),fingerprint(data),request_id=Journal.request_id(request.headers.get('Idempotency-Key'))))
    return routes
