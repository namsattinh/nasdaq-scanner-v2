#!/usr/bin/env bash
# Provision the Always Free footprint from OCI Cloud Shell (browser). DRY-RUN by default.
#   bash provision_always_free.sh            # checks quotas/limits/existing usage, prints plan
#   bash provision_always_free.sh --apply    # creates resources ONLY after owner approval
# Creates (all Always Free eligible): VCN + public subnet + IGW + route + security list (22/80/443),
# 1x VM.Standard.A1.Flex (default 1 OCPU / 6 GB, 50 GB boot), private Object Storage bucket,
# dynamic group + policy limited to that bucket (instance principal, no keys), and a budget alert.
# Stops (exit 3) if any limit would be exceeded. Never upgrades to Pay As You Go.
set -euo pipefail
APPLY=0; [[ "${1:-}" == "--apply" ]] && APPLY=1
: "${COMPARTMENT_OCID:?export COMPARTMENT_OCID (use a dedicated compartment)}"
: "${SSH_ADMIN_PUBKEY_FILE:?export SSH_ADMIN_PUBKEY_FILE (Cloud Shell-generated admin key, not a personal key)}"
OCPUS="${OCPUS:-1}"; MEM_GB="${MEM_GB:-6}"; BOOT_GB="${BOOT_GB:-50}"
NAME="${NAME:-nasdaq-scanner-v2}"; BUCKET="${BUCKET:-nasdaq-scanner-v2-backups}"
TENANCY="$(oci iam compartment list --all --compartment-id-in-subtree true --query 'data[0]."compartment-id"' --raw-output 2>/dev/null || true)"
TENANCY="${OCI_TENANCY:-${TENANCY:-$OCI_CLI_TENANCY}}"
AD="$(oci iam availability-domain list --compartment-id "$TENANCY" --query 'data[0].name' --raw-output)"

echo "== Account tier check"
oci limits value list --compartment-id "$TENANCY" --service-name compute --all \
  --query "data[?name=='standard-a1-core-count' || name=='standard-a1-memory-count'].{name:name,value:value,ad:\"availability-domain\"}" --output table || true

echo "== Existing A1 usage in tenancy (Always Free total: 4 OCPU / 24 GB across all A1 instances)"
used=$(oci compute instance list --compartment-id "$TENANCY" --all --lifecycle-state RUNNING \
  --query "sum(data[?shape=='VM.Standard.A1.Flex'].\"shape-config\".ocpus)" --raw-output 2>/dev/null || echo 0)
echo "A1 OCPUs in use (root compartment only; check others in console): ${used:-0}"
if awk "BEGIN{exit !(${used:-0} + $OCPUS > 4)}"; then echo "STOP: would exceed 4 Always Free A1 OCPUs"; exit 3; fi
if (( MEM_GB > 24 || BOOT_GB < 47 || BOOT_GB > 200 )); then echo "STOP: memory/boot outside Always Free"; exit 3; fi

echo "== Plan: VCN/subnet/IGW, A1.Flex ${OCPUS} OCPU/${MEM_GB} GB, boot ${BOOT_GB} GB, bucket ${BUCKET}, dyn-group+policy, budget alert"
if (( APPLY == 0 )); then echo "DRY RUN only. Re-run with --apply after owner approval."; exit 0; fi

read -r -p "Type 'I APPROVE ALWAYS FREE ONLY' to continue: " ok
[[ "$ok" == "I APPROVE ALWAYS FREE ONLY" ]] || { echo "aborted"; exit 1; }

vcn=$(oci network vcn create -c "$COMPARTMENT_OCID" --cidr-blocks '["10.20.0.0/16"]' --display-name "$NAME-vcn" --wait-for-state AVAILABLE --query data.id --raw-output)
igw=$(oci network internet-gateway create -c "$COMPARTMENT_OCID" --vcn-id "$vcn" --is-enabled true --display-name "$NAME-igw" --wait-for-state AVAILABLE --query data.id --raw-output)
rt=$(oci network route-table create -c "$COMPARTMENT_OCID" --vcn-id "$vcn" --display-name "$NAME-rt" \
  --route-rules "[{\"destination\":\"0.0.0.0/0\",\"networkEntityId\":\"$igw\"}]" --wait-for-state AVAILABLE --query data.id --raw-output)
ingress='[{"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":22,"max":22}}},
 {"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":80,"max":80}}},
 {"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":443,"max":443}}}]'
sl=$(oci network security-list create -c "$COMPARTMENT_OCID" --vcn-id "$vcn" --display-name "$NAME-sl" \
  --egress-security-rules '[{"protocol":"all","destination":"0.0.0.0/0"}]' --ingress-security-rules "$ingress" \
  --wait-for-state AVAILABLE --query data.id --raw-output)
subnet=$(oci network subnet create -c "$COMPARTMENT_OCID" --vcn-id "$vcn" --cidr-block 10.20.1.0/24 --display-name "$NAME-subnet" \
  --route-table-id "$rt" --security-list-ids "[\"$sl\"]" --wait-for-state AVAILABLE --query data.id --raw-output)
image=$(oci compute image list -c "$COMPARTMENT_OCID" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
  --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output)
inst=$(oci compute instance launch -c "$COMPARTMENT_OCID" --availability-domain "$AD" --shape VM.Standard.A1.Flex \
  --shape-config "{\"ocpus\":$OCPUS,\"memoryInGBs\":$MEM_GB}" --boot-volume-size-in-gbs "$BOOT_GB" \
  --image-id "$image" --subnet-id "$subnet" --assign-public-ip true --display-name "$NAME-vm" \
  --ssh-authorized-keys-file "$SSH_ADMIN_PUBKEY_FILE" --wait-for-state RUNNING --query data.id --raw-output)
echo "instance: $inst"
oci os bucket create -c "$COMPARTMENT_OCID" --name "$BUCKET" --public-access-type NoPublicAccess --storage-tier Standard >/dev/null
dg=$(oci iam dynamic-group create --name "$NAME-dg" --description "scanner VM" \
  --matching-rule "ALL {instance.id = '$inst'}" --query data.id --raw-output)
oci iam policy create -c "$COMPARTMENT_OCID" --name "$NAME-backup-policy" --description "VM may write backups to one bucket" \
  --statements "[\"Allow dynamic-group $NAME-dg to manage objects in compartment id $COMPARTMENT_OCID where all {target.bucket.name='$BUCKET', any {request.permission='OBJECT_CREATE', request.permission='OBJECT_INSPECT', request.permission='OBJECT_READ'}}\"]" >/dev/null
if [[ -n "${BUDGET_EMAIL:-}" ]]; then
  b=$(oci budgets budget create -c "$TENANCY" --amount 1 --reset-period MONTHLY --target-type COMPARTMENT \
      --targets "[\"$COMPARTMENT_OCID\"]" --display-name "$NAME-budget" --query data.id --raw-output)
  oci budgets alert-rule create --budget-id "$b" --type ACTUAL --threshold 0.01 --threshold-type ABSOLUTE \
      --recipients "$BUDGET_EMAIL" --message "Any spend on nasdaq-scanner-v2 compartment" >/dev/null
fi
oci compute instance list-vnics --instance-id "$inst" --query 'data[0]."public-ip"' --raw-output
echo "Done. Record OCIDs in the private ops notes (not GitHub)."
