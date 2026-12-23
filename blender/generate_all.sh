#!/bin/bash
BLENDER="/home/leon/blender-5.2.0-linux-x64/blender"
cd /home/leon/Downloads/shots/blender
for arch in $(grep '^from \. import' archetypes/__init__.py | awk '{print $4}'); do
  echo "=== $arch ==="
  $BLENDER --background --python archetype_generator.py -- \
    --archetype-id "$arch" \
    --props-lib "props_library.blend" \
    --out "../templates/$arch" > /dev/null
done
echo "DONE"
