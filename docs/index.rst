heiST documentation
===================

HeiST is a platform for hands-on security training. Students work in their own
challenge instances. Instructors manage exercises, artifacts, and grading.
Platform operators maintain the installation and its monitoring services.

Choose a guide
--------------

* :doc:`student/getting-started` for account access, the VPN, and your first investigation.
* :doc:`administration/README` for exercise authoring, users, and running instances.
* :doc:`administration/UPDATES` for deployment, database backups, and recovery.
* :doc:`administration/MONITORING` and :doc:`administration/CHALLENGE-TELEMETRY` for service health and research recordings.
* :doc:`development/README` and :doc:`testing/README` for contributing and testing changes.

.. image:: ../assets/screenshots/student_dashboard_light.png
   :alt: Student dashboard showing the challenge library, progress, and workspace navigation

.. toctree::
   :caption: Student guide
   :maxdepth: 2
   :hidden:

   student/getting-started
   student/challenges
   student/connection-help

.. toctree::
   :caption: Administration
   :maxdepth: 2
   :hidden:

   administration/README
   administration/MANAGEMENT
   administration/INSTALLATION
   administration/UPDATES
   administration/OFFLINE-RUNTIME
   administration/VPN

.. toctree::
   :caption: Monitoring and research
   :maxdepth: 2
   :hidden:

   administration/MONITORING
   administration/CHALLENGE-TELEMETRY
   administration/TRAINING-DATA
   administration/LOG-ARCHIVING

.. toctree::
   :caption: Development
   :maxdepth: 2
   :hidden:

   development/README
   development/ARCHITECTURE
   development/FRONTEND
   development/WEB-API
   development/TRANSLATIONS
   development/DOCUMENTATION

.. toctree::
   :caption: Testing and validation
   :maxdepth: 2
   :hidden:

   testing/README
   testing/TEST-CONCEPT
   testing/LOCAL-APPLIANCE
   testing/MONITORING
   testing/UI-VERIFICATION
   validation/rollouts
   validation/legacy-appliance

.. toctree::
   :caption: Operator tools
   :maxdepth: 2
   :hidden:

   operator-tools/README
   operator-tools/ova-conversion
