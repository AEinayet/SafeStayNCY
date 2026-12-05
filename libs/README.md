# Windows local-filesystem adapter

`hadoop-bare-naked-local-fs-0.1.0.jar` is a local filesystem adapter used by Spark
to read/write local files on Windows without winutils.exe. It does not implement
assignment transformations, APIs, geographic calculations, or rankings.

- Project: https://github.com/globalmentor/hadoop-bare-naked-local-fs
- License: Apache-2.0
- Maven coordinates: com.globalmentor:hadoop-bare-naked-local-fs:0.1.0
- Download: https://repo.maven.apache.org/maven2/com/globalmentor/hadoop-bare-naked-local-fs/0.1.0/hadoop-bare-naked-local-fs-0.1.0.jar
- Setup verified the JAR against the repository's published SHA-1 checksum.

Keep this JAR with the source when sharing the Windows setup. Document the
environment dependency in the report. It is not needed for a normal Linux Spark
installation; remove the adapter-specific configuration if using Linux's default FS.
