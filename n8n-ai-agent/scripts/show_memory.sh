# Muestra las conversaciones guardadas en Valkey. Se ejecuta DENTRO del contenedor:
#   docker compose exec -T valkey sh < scripts/show_memory.sh
# La contraseña la toma valkey-cli de la variable REDISCLI_AUTH, que define docker-compose.yml.
claves=$(valkey-cli --scan)
if [ -z "$claves" ]; then
  echo "(no hay conversaciones guardadas)"
fi
for clave in $claves; do
  echo "== sesión: $clave   caduca en $(valkey-cli ttl "$clave") s   mensajes: $(valkey-cli llen "$clave")"
  valkey-cli lrange "$clave" 0 -1
done
