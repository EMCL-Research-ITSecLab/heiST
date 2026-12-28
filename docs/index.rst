heiST documentation
===================

heiST (Heidelberg Security Training) runs hands-on security exercises. A
challenge describes the objectives, machines, networks and flags. When you
start an investigation, heiST assigns you a lab instance. The course VPN
connects your computer to that instance, and heiST records the flags you
submit.

Start here
----------

* **I'm taking a course.** :doc:`Sign in, connect to the VPN and start a lab <student/getting-started>`.
* **I'm teaching a course.** :doc:`Prepare and publish your first challenge <administration/first-course>`.
* **I want to host heiST.** :doc:`Check the deployment options and plan an installation <administration/INSTALLATION>`.

.. image:: ../assets/screenshots/student_dashboard_light.png
   :alt: Student overview with the challenge library and training progress
   :width: 850px

.. toctree::
   :caption: Take a course
   :maxdepth: 2
   :hidden:

   student/getting-started
   student/challenges
   student/connection-help

.. toctree::
   :caption: Teach a course
   :maxdepth: 2
   :hidden:

   administration/first-course
   administration/README
   administration/MANAGEMENT

.. toctree::
   :caption: Host and operate heiST
   :maxdepth: 2
   :hidden:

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
