# Security

Use GitHub's private vulnerability reporting for suspected security issues. If the repository does not offer that option, contact the maintainer privately before sharing reproduction details. Include the Relay version, the affected client and a synthetic reproduction. Keep local keys, credentials, project files and raw app traces out of public reports.

The Relay endpoints bind to loopback and require locally generated keys. The OpenCode integration delegates tool execution and permissions to OpenCode. T3 Code's optional native read access is scoped to the registered MultiTool project. Treat a user able to read the local runtime keys as having access to the registered Relay services.
