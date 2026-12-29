#!/bin/sh
# azd deploys one container app per service; the same images also run the other apps and jobs.
set -eu
rg=$(azd env get-value AZURE_RESOURCE_GROUP)
app_image=$(azd env get-value SERVICE_APP_IMAGE_NAME)
oracle_image=$(azd env get-value SERVICE_ORACLE_IMAGE_NAME)
for name in $(azd env get-value APP_CONTAINER_APPS); do
  echo "app image -> $name"; az containerapp update -g "$rg" -n "$name" --image "$app_image" -o none
done
for name in $(azd env get-value ORACLE_CONTAINER_APPS); do
  echo "oracle image -> $name"; az containerapp update -g "$rg" -n "$name" --image "$oracle_image" -o none
done
for name in $(azd env get-value APP_JOBS); do
  echo "app image -> job $name"; az containerapp job update -g "$rg" -n "$name" --image "$app_image" -o none
done
for name in $(azd env get-value ORACLE_IMAGE_JOBS); do
  echo "oracle image -> job $name"; az containerapp job update -g "$rg" -n "$name" --image "$oracle_image" -o none
done
echo
echo "Federation portal: $(azd env get-value FED_PORTAL_URL)"
echo "Bank-A portal:     $(azd env get-value BANK_A_PORTAL_URL)"
echo "Bank-B portal:     $(azd env get-value BANK_B_PORTAL_URL)"
echo "Evaluation:        az containerapp job start -g $rg -n $(azd env get-value EVAL_JOB)"
