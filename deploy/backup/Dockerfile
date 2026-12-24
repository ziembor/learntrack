# db-backup (ADR-19): PostgreSQL 19 client tools + age. Full and block-level incremental backups.
FROM postgres:19.0-alpine@sha256:6b82e2d3451fb17269ec8993e3aaad8e02f8d729c8c207a0a3cb83a3e938b6b8
RUN apk add --no-cache age \
 && mkdir -p /backups \
 && chown 10001:10001 /backups
COPY backup.sh restore.sh /usr/local/bin/
RUN chmod 0555 /usr/local/bin/backup.sh /usr/local/bin/restore.sh
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/backup.sh"]
CMD ["loop"]
