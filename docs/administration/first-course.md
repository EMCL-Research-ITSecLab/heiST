# Publish your first challenge

Start here if you have administrator access to a working heiST installation and
want to prepare a course. If you are setting up the platform itself, start with
[hosting heiST](INSTALLATION.md).

## 1. Prepare the course

- Check **Settings** for registration, accounts and roles. Choose whether students
  will create accounts with a lecture code or receive accounts from your
  institution. If you open self-registration, check that the lecture code and
  legal links are configured before distributing the code privately.
- Prepare the exercise objectives, an Open Virtual Appliance (OVA) image for
  each guest that needs its own image, and at least one testable flag. A flag is
  the value students submit as evidence that they completed an objective.
- Write down the guest entry point, service and port, login method, and any
  certificate authority or host fingerprint students need to verify. Keep guest
  credentials separate from heiST account credentials.

## 2. Create and review the challenge

1. Open **Artifacts**, upload the OVA images and wait until they are available.
   A completed transfer can still be undergoing validation.
2. Open **Create challenge**. Enter the instructions, add the machines and
   attach them to named networks. Enable student access on the intended entry
   network and check the topology preview.
3. Define flags, point values and any hints. Keep the exercise unavailable to
   students while you save and review it. To reuse an existing definition, see
   [Import an exercise from YAML](README.md#import-an-exercise-from-yaml).
4. Wait for template import to finish. Review readiness in **Challenges** and
   inspect any failed import before retrying.

## 3. Test the student experience

Use a test installation or a test window before students start. Make the saved
challenge available for the test once its imports are ready. Sign in with an
ordinary student account and follow the [first lab walkthrough](../student/getting-started.md).
Confirm you can launch, reach the intended guest service over the VPN, submit a
test flag, and stop the instance. Check **Running challenges** for cleanup and
review [grading](MANAGEMENT.md#grading-and-moodle-export).

Review the [pool policy](MANAGEMENT.md#capacity-and-pool-policy) if you expect many students to start
together. Share the heiST URL, enrolment steps, exercise name and guest access
instructions with the class. Link students to the
[connection checklist](../student/connection-help.md) so they know what to
include when asking for help.
