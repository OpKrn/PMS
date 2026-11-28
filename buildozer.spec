[app]

title = Procurement Management System
package.name = pms
package.domain = org.opkrn
source.dir = .
source.include_exts = py,kv,png,jpg,atlas,svg
source.exclude_dirs = .git,.github,Documentation,Submission_Deliverables,tests,build,dist,__pycache__
version = 1.1.0
requirements = python3,kivy==2.3.1
orientation = portrait
fullscreen = 0

android.api = 35
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 1
