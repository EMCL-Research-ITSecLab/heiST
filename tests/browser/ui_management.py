"""Administrator workflows against the built UI and synthetic HTTP fixtures."""
import json
from copy import deepcopy

from tests.browser.support import BrowserFixture
from tests.browser.showcase_data import responses


class ManagementBrowserTests(BrowserFixture):
    def test_research_policy_previews_and_recording_deletion_stays_pending(self):
        self.settled('/research-attempts')
        self.page.get_by_text('Keep recordings indefinitely.', exact=True).wait_for()
        self.page.get_by_label('Retention in days (leave blank to keep indefinitely)').fill('30')
        self.page.get_by_role('button', name='Preview change', exact=True).click()
        dialog = self.page.get_by_role('dialog', name='Review retention change')
        dialog.get_by_text('#91', exact=True).wait_for()
        self.assertEqual(self.mutations[-1][0], 'admin/research/retention/preview')
        dialog.get_by_role('button', name='Apply', exact=True).click()
        self.page.get_by_text('Keep recordings for 30 days after an attempt ends.', exact=True).wait_for()
        self.assertEqual(json.loads(self.mutations[-1][1]), {'days':30,'fingerprint':'b'*64})

        self.page.get_by_role('button', name='Delete recording', exact=True).click()
        dialog = self.page.get_by_role('dialog', name='Delete recording')
        dialog.get_by_role('button', name='Queue deletion', exact=True).click()
        self.page.get_by_text('Deletion pending', exact=True).wait_for()
        self.assertEqual(self.mutations[-1][0], 'research/attempts/91/recording')
        self.assertEqual(json.loads(self.mutations[-1][1]), {'confirm_attempt':'91'})
        self.assertEqual(self.page.get_by_text('Deleted', exact=True).count(), 0)

    def test_research_viewer_browses_attempts_but_only_admin_manages_grants(self):
        self.role = 'research_viewer'
        self.settled('/research-attempts')
        table = self.page.get_by_role('table', name='Research attempts')
        table.get_by_text('#102', exact=True).wait_for()
        self.assertEqual(self.page.get_by_role('heading', name='Manage research access').count(), 0)
        self.page.get_by_label('Exercise name or attempt ID').fill('glass')
        self.page.get_by_role('button', name='Filter', exact=True).click()
        self.page.wait_for_function(
            "() => performance.getEntriesByType('resource').some(entry => entry.name.includes('q=glass'))")

        self.role = 'admin'
        self.settled('/research-attempts')
        self.page.get_by_label('User ID', exact=True).fill('2')
        self.page.get_by_label('Exercise ID', exact=True).fill('4')
        self.page.get_by_label('Permission', exact=True).select_option('training_operator')
        self.page.get_by_role('button', name='Apply', exact=True).click()
        self.page.get_by_text('Changes saved.', exact=True).wait_for()
        endpoint, body, headers = self.mutations[-1]
        self.assertEqual(endpoint, 'admin/research/grants')
        self.assertEqual(json.loads(body), {'user_id':'2','exercise_id':'4',
                                            'permission':'training_operator','enabled':True})
        self.assertEqual(headers['x-csrf-token'], 'a'*64)

    def test_research_inspection_opens_over_attempts_and_reports_coverage(self):
        self.role = 'research_viewer'
        self.settled('/research-attempts')
        row = self.page.get_by_role('row').filter(has_text='#91')
        opener = row.get_by_role('button', name='Inspect recording')
        opener.click()
        dialog = self.page.get_by_role('dialog', name='Recording for attempt #91')
        table = dialog.get_by_role('table', name='Capture stream')
        table.get_by_role('row').filter(has_text='Host events').get_by_text('2 / 3').wait_for()
        table.get_by_role('row').filter(has_text='Network packets').get_by_text('37', exact=True).wait_for()
        self.assertEqual(dialog.get_by_role('link', name='Download private dataset (.tar.zst)').count(), 0)
        dialog.get_by_role('button', name='Close', exact=True).click()
        opener.focus()
        self.responses['research/attempts/91/recording']['data']['may_export'] = True
        opener.click()
        link = dialog.get_by_role('link', name='Download private dataset (.tar.zst)')
        link.wait_for()
        self.assertEqual(link.get_attribute('href'), '/api/research/attempts/91/export')

    def setUp(self):
        super().setUp()
        self.role='admin'
        self.responses=responses()

    def settled(self,path):
        self.visit(path)
        self.page.wait_for_function("!document.querySelector('main .loading')")

    def test_challenge_column_sorting_applies_before_pagination(self):
        self.responses['admin/challenges']['data']['challenges'] = [
            {'id': i, 'name': f'Exercise {i}', 'category': 'web', 'active_deployments': i}
            for i in range(25, 0, -1)]
        self.settled('/manage-ctf')
        table = self.page.locator('table').first
        self.assertIn('Exercise 1', table.locator('tbody tr').first.inner_text())
        table.get_by_role('columnheader', name='Instances', exact=True).click()
        table.get_by_role('columnheader', name='Instances', exact=True).click()
        self.assertEqual(table.get_by_role('columnheader', name='Instances').get_attribute('aria-sort'), 'descending')
        self.assertIn('Exercise 25', table.locator('tbody tr').first.inner_text())
        self.assertEqual(table.locator('tbody tr').count(), 20)

    def test_fresh_unverified_coverage_is_distinct_from_missing_or_stale_evidence(self):
        for status in ('unknown', 'stale', 'unavailable'):
            with self.subTest(status=status):
                self.responses['admin/operations'] = {'success': True, 'data': {
                    'database': 'ready', 'archive': {'status': 'success'},
                    'monitoring': {'status': status, 'checks': [
                        {'id': 'host.end_to_end', 'label': 'End-to-end', 'state': 'unknown', 'summary': 'Canary required'}]}}}
                self.settled('/operations')
                main = self.page.get_by_role('main')
                warning = main.get_by_text('Current monitoring evidence is unavailable or stale.', exact=True)
                if status == 'unknown':
                    self.assertEqual(warning.count(), 0)
                    main.get_by_text('1 checks need verification.', exact=False).wait_for()
                    main.get_by_text('No failed checks in the current monitoring receipt.', exact=True).wait_for()
                else:
                    warning.wait_for()
                    self.assertEqual(main.get_by_text('No failed checks in the current monitoring receipt.', exact=True).count(), 0)

    def test_monitoring_warning_is_visible_and_can_be_filtered(self):
        self.responses['admin/operations'] = {'success': True, 'data': {
            'database': 'ready', 'archive': {'status': 'success'},
            'monitoring': {'status': 'warning', 'checks': [
                {'id': 'storage', 'label': 'Proxmox storage capacity', 'state': 'warning',
                 'summary': 'Local thin pool is 94.7% full'},
                {'id': 'database', 'label': 'PostgreSQL connection', 'state': 'ok'},
            ]}}}
        self.settled('/operations')
        self.page.get_by_text('Local thin pool is 94.7% full', exact=False).wait_for()
        self.page.get_by_role('link', name='Health', exact=True).click()
        checks = self.page.get_by_role('grid', name='Platform monitoring checks')
        checks.get_by_text('PostgreSQL connection', exact=True).wait_for()
        toggle = self.page.get_by_role('switch', name='Show only checks that need attention')
        self.assertFalse(toggle.is_checked())
        toggle.press('Space')
        self.assertTrue(toggle.is_checked())
        self.assertEqual(checks.get_by_text('PostgreSQL connection', exact=True).count(), 0)
        self.assertEqual(checks.get_by_text('Proxmox storage capacity', exact=True).count(), 1)
        self.page.get_by_text('Show only checks that need attention', exact=True).click()
        self.assertFalse(toggle.is_checked())
        self.assertEqual(checks.get_by_text('PostgreSQL connection', exact=True).count(), 1)
        column = checks.get_by_role('columnheader', name='Check', exact=True)
        column.press('Enter')
        self.assertEqual(column.get_attribute('aria-sort'), 'ascending')
        self.assertIn('PostgreSQL connection', checks.get_by_role('row').nth(1).inner_text())

    def test_vm_action_previews_exact_target_and_reports_queued_not_finished(self):
        self.settled('/manage-instances?instance=101')
        self.page.get_by_role('button',name='Shut down',exact=True).first.click()
        dialog=self.page.get_by_role('dialog')
        dialog.get_by_text('100000101',exact=False).wait_for()
        dialog.get_by_role('button',name='Shut down',exact=True).click()
        dialog.wait_for(state='detached')
        self.assertEqual(self.mutations[-1][0],'admin/instances/101/machines/100000101')
        self.assertEqual(json.loads(self.mutations[-1][1]),{'action':'shutdown','expected':'a'*64})
        self.page.get_by_role('link',name='View progress',exact=True).wait_for()
        self.assertIn('queued',self.page.get_by_role('main').inner_text().lower())

    def test_failed_preview_blocks_confirmation_and_can_be_cancelled(self):
        self.context.route('**/api/admin/instances/101/preview?**',lambda route:route.fulfill(status=409,json={'success':False,'message':'Instance changed; refresh'}))
        self.settled('/manage-instances?instance=101')
        self.page.get_by_role('button',name='Rebuild',exact=True).first.click()
        dialog=self.page.get_by_role('dialog')
        dialog.get_by_text('Instance changed; refresh',exact=True).wait_for()
        self.assertTrue(dialog.get_by_role('button',name='Rebuild',exact=True).is_disabled())
        dialog.get_by_role('button',name='Cancel',exact=True).click()
        self.assertEqual(self.mutations,[])

    def test_reconciliation_requires_checks_and_exact_operation_id(self):
        self.settled('/operations?tab=jobs&scope=user&resource=2')
        self.page.locator('summary').filter(has_text='admin_rebuild').click()
        self.page.get_by_role('button',name='Record reconciliation',exact=True).click()
        dialog=self.page.get_by_role('dialog')
        confirm=dialog.get_by_role('button',name='Mark reconciled',exact=True)
        self.assertTrue(confirm.is_disabled())
        dialog.get_by_label('Recovery checks',exact=True).fill('Verified VM and assignment state on disposable fixture')
        dialog.get_by_label('Type operation ID',exact=True).fill('a'*32)
        self.assertTrue(confirm.is_disabled())
        dialog.get_by_label('Type operation ID',exact=True).fill('b'*32)
        confirm.click();dialog.wait_for(state='detached')
        endpoint,body,_=self.mutations[-1]
        self.assertEqual(endpoint,'admin/jobs/'+'b'*32+'/resolve')
        self.assertEqual(json.loads(body)['confirmation'],'b'*32)

    def test_only_queued_history_offers_cancellation(self):
        operation=self.responses['admin/jobs/user/2']['data']['operations'][1]
        operation['state']='QUEUED'
        self.settled('/operations?tab=jobs&scope=user&resource=2')
        self.page.locator('summary').filter(has_text='admin_rebuild').click()
        self.page.get_by_role('button',name='Cancel queued operation',exact=True).click()
        self.page.get_by_role('dialog').get_by_role('button',name='Cancel operation',exact=True).click()
        self.assertEqual(self.mutations[-1][0],'admin/jobs/'+'b'*32+'/cancel')
        operation['state']='RUNNING'
        self.settled('/operations?tab=jobs&scope=user&resource=2')
        self.page.locator('summary').filter(has_text='admin_rebuild').click()
        self.assertEqual(self.page.get_by_role('button',name='Cancel queued operation',exact=True).count(),0)

    def test_pool_policy_uses_revision_and_bounds_manual_target(self):
        self.settled('/operations?tab=capacity')
        self.page.get_by_role('button',name='Configure pool',exact=True).click()
        dialog=self.page.get_by_role('dialog')
        copies=dialog.get_by_label('Ready copies',exact=True)
        self.assertTrue(copies.is_disabled())
        dialog.get_by_label('Use a manual pool target',exact=True).check()
        copies.fill('11')
        self.assertTrue(dialog.get_by_role('button',name='Save pool policy',exact=True).is_disabled())
        copies.fill('2');dialog.get_by_role('button',name='Save pool policy',exact=True).click()
        dialog.wait_for(state='detached')
        self.assertEqual(self.mutations[-1][0],'admin/pools/4')
        self.assertEqual(json.loads(self.mutations[-1][1]),{'size':2,'enabled':True,'expected_revision':0})

    def test_edit_overlay_reloads_all_fields_when_switching_exercises(self):
        other=deepcopy(self.responses['admin/challenges/4/configuration'])
        other['data']['definition'].update(name='Second exercise',description='Different description',hint='Different hint')
        other['data']['definition']['vms'][0]['name']='second-machine'
        self.responses['admin/challenges/5/configuration']=other
        self.settled('/create-ctf?edit=4')
        self.page.get_by_label('Challenge name',exact=True).fill('Unsaved first exercise')
        self.page.evaluate("() => {history.pushState({}, '', '/create-ctf?edit=5'); window.dispatchEvent(new PopStateEvent('popstate'));}")
        self.page.wait_for_function("document.querySelector('[name=name]')?.value === 'Second exercise'")
        self.assertEqual(self.page.get_by_label('General hint (optional)',exact=True).input_value(),'Different hint')
        self.assertEqual(self.page.get_by_role('group',name='Machine 1',exact=True).get_by_label('Machine name',exact=True).input_value(),'second-machine')
        for identifier,name in [(4,'The Glass Directory'),(5,'Second exercise'),(4,'The Glass Directory')]:
            self.settled(f'/manage-ctf?edit={identifier}')
            dialog=self.page.get_by_role('dialog')
            dialog.get_by_label('Challenge name',exact=True).wait_for()
            self.assertEqual(dialog.get_by_label('Challenge name',exact=True).input_value(),name)
            self.assertLessEqual(dialog.evaluate('el => el.getBoundingClientRect().height'),self.page.viewport_size['height'])
            dialog.get_by_role('button',name='Close',exact=True).click()
            dialog.wait_for(state='detached')
        self.settled('/manage-ctf')
        self.page.get_by_role('button',name='Leaderboard',exact=True).first.click()
        self.page.get_by_role('dialog').wait_for()
        self.page.keyboard.press('Escape')
        self.assertEqual(self.page.get_by_role('dialog').count(),0)

    def test_native_review_receipt_has_guarded_reconciliation_workflow(self):
        operation={'id':'c'*32,'scope':'user','resource':1,'action':'launch_challenge','state':'NEEDS_REVIEW','started':'2026-11-19T09:00:00Z'}
        self.responses['admin/jobs/user/1']={'success':True,'data':{'current':operation,'operations':[operation]}}
        self.settled('/operations?tab=jobs&scope=user&resource=1')
        self.page.locator('summary').filter(has_text='launch_challenge').click()
        self.page.get_by_role('button',name='Record reconciliation',exact=True).click()
        dialog=self.page.get_by_role('dialog')
        self.assertTrue(dialog.get_by_role('button',name='Mark reconciled').is_disabled())
        dialog.get_by_label('Recovery checks',exact=True).fill('Confirmed assignment and virtual machine state')
        dialog.get_by_label('Type operation ID',exact=True).fill('c'*32)
        dialog.get_by_role('button',name='Mark reconciled').click()
        dialog.wait_for(state='detached')
        self.assertEqual(self.mutations[-1][0],'admin/jobs/user/1/reconcile')

    def test_assisted_grading_uses_explicit_student_and_reason(self):
        self.settled('/operations?tab=grading')
        self.page.get_by_label('Grading challenge',exact=True).select_option('4')
        self.page.get_by_label('Student user ID',exact=True).fill('2')
        self.page.get_by_label('Student username confirmation',exact=True).fill('student2')
        self.page.get_by_label('Student flag',exact=True).fill('synthetic-test-flag')
        self.page.get_by_label('Reason for assisted submission',exact=True).fill('Student reported browser submission failure')
        self.page.get_by_role('button',name='Submit for student',exact=True).click()
        self.page.wait_for_function("document.querySelector('input[type=password]').value === ''")
        self.assertEqual(self.mutations[-1][0],'admin/grading/submissions')
        self.assertEqual(json.loads(self.mutations[-1][1])['user_id'],2)

    def test_language_switch_preserves_editor_input_and_api_values(self):
        self.settled('/create-ctf?edit=4')
        self.page.get_by_label('Challenge name',exact=True).fill('Student-authored exercise title')
        self.page.get_by_label('Language / Sprache',exact=True).select_option('de')
        self.page.wait_for_function("document.documentElement.lang === 'de'")
        self.assertEqual(self.page.get_by_label('Übungsname',exact=True).input_value(),'Student-authored exercise title')
        self.assertEqual(self.page.get_by_label('Schwierigkeit',exact=True).input_value(),'medium')
        self.assertEqual(self.page.get_by_label('Flag-Wert',exact=True).input_value(),'synthetic-private-value')
        self.page.get_by_role('button',name='Konfiguration speichern',exact=True).click()
        self.page.wait_for_url('**/manage-ctf')
        definition=json.loads(self.mutations[-1][1])['definition']
        self.assertEqual(definition['name'],'Student-authored exercise title')
        self.assertEqual(definition['difficulty'],'medium')
        self.assertEqual(definition['category'],'web')
        self.assertEqual(definition['flags'][0]['flag'],'synthetic-private-value')
        self.page.reload()
        self.page.get_by_role('heading',name='Übungen verwalten',exact=True).wait_for()
        self.assertEqual(self.page.get_by_label('Language / Sprache').input_value(),'de')
        self.page.get_by_label('Language / Sprache').select_option('en')
        self.page.get_by_role('heading',name='Manage challenges',exact=True).wait_for()

    def test_german_pages_fit_phone_width_and_keep_authored_names(self):
        self.page.set_viewport_size({'width':390,'height':844})
        self.context.add_init_script("localStorage.setItem('heist-language','de')")
        for route in ['/dashboard','/manage-ctf','/operations?tab=grading','/challenge?id=4']:
            self.settled(route)
            self.assertEqual(self.page.locator('html').get_attribute('lang'),'de')
            self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'),390)
            self.assertEqual(self.page.locator('main [role=alert]').count(),0)
        self.assertIn('The Glass Directory',self.page.get_by_role('main').inner_text())

    def test_paused_configuration_editor_sends_structured_identity_preserving_definition(self):
        self.settled('/create-ctf?edit=4')
        self.page.get_by_role('heading',name='Edit challenge',exact=True).wait_for()
        machines=self.page.get_by_role('group',name='Machine 1',exact=True)
        self.assertTrue(self.page.get_by_role('button',name='Add machine',exact=False).is_disabled())
        self.assertTrue(machines.get_by_role('combobox', name='OVA artifact', exact=True).is_disabled())
        machines.get_by_label('CPU cores',exact=True).fill('3')
        machines.get_by_label('Memory (GiB)',exact=True).fill('4')
        self.page.get_by_role('button',name='Add network',exact=False).click()
        network=self.page.get_by_role('group',name='Network 2',exact=True)
        network.get_by_label('Network name',exact=True).fill('internal')
        network.get_by_label('Student accessible',exact=True).uncheck()
        network.get_by_label('DMZ',exact=True).check()
        network.get_by_label('directory',exact=True).check()
        self.page.get_by_role('button',name='Save configuration',exact=True).click()
        self.page.wait_for_url('**/manage-ctf')
        endpoint,body,_=self.mutations[-1]
        self.assertEqual(endpoint,'admin/challenges/4/configuration')
        value=json.loads(body)
        self.assertEqual(value['expected'],'f'*64)
        definition=value['definition']
        self.assertIsInstance(definition['vms'],list)
        self.assertIsInstance(definition['subnets'],list)
        self.assertIsInstance(definition['flags'],list)
        self.assertIsInstance(definition['hints'],list)
        self.assertEqual(definition['vms'][0]['id'],41)
        self.assertEqual((definition['vms'][0]['cores'],definition['vms'][0]['ram_gb']),(3,4))
        self.assertEqual(definition['flags'][0]['id'],401)
        self.assertEqual(definition['subnets'][1],{'name':'internal','dmz':True,'accessible':False,'attached_vms':['directory']})
        self.assertFalse(definition['isActive'])
        self.assertNotIn('image',definition)

    def test_revision_inspection_keeps_flag_values_out_of_rendered_page(self):
        self.settled('/manage-ctf?exercise=4')
        self.page.get_by_role('button',name='Inspect revision',exact=True).click()
        self.page.get_by_role('heading',name='Revision 1',exact=True).wait_for()
        self.assertEqual(self.page.get_by_role('img',name='Challenge network preview').count(),1)
        self.assertNotIn('synthetic-private-value',self.page.locator('body').inner_text())
        self.page.get_by_role('button',name='Clone as draft',exact=True).click()
        dialog=self.page.get_by_role('dialog')
        dialog.get_by_label('New draft name',exact=True).fill('')
        self.assertTrue(dialog.get_by_role('button',name='Clone draft',exact=True).is_disabled())
        dialog.get_by_role('button',name='Cancel',exact=True).click()
        self.assertEqual(self.mutations,[])

    def test_capacity_uncertainty_and_recorded_maintenance_history(self):
        self.responses['admin/overview']['data']['host']={'status':'unavailable'}
        self.settled('/operations?tab=capacity')
        self.page.get_by_text('Live host measurements could not be verified.',exact=True).wait_for()
        self.settled('/operations?tab=maintenance')
        self.assertIn('Pending administrator requests',self.page.get_by_role('main').inner_text())
        self.assertIn('RECOVERY_REQUIRED',self.page.get_by_role('main').inner_text())
        self.assertEqual(self.mutations,[])
