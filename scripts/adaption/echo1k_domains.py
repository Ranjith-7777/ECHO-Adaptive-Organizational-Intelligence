"""Hand-authored workflow families. Each row specifies a different operational system."""

# workflow | asset/action object | initiating condition | plausible adverse outcome |
# historically useful control | documented prerequisite | downstream gate
TRAIN_DOMAINS = {
    "engineering": """
calibration bench | torque readings | a probe was swapped during the shift | the quality gate used the wrong tolerance | probe-ID reconciliation | an immutable calibration certificate for each probe | commissioning sign-off
thermal qualification | temperature checkpoints | cooling power was interrupted | the endurance trial exceeded its heat envelope | battery-backed checkpoint capture | monitoring power on an independent circuit | enclosure acceptance
firmware certification | signed radio images | the controller rebooted during installation | two incompatible firmware revisions remained active | atomic bank switching | a verified secondary firmware bank | radio fleet approval
test instrumentation | pressure traces | the logger clock jumped after synchronization | operators compared noncontemporaneous measurements | monotonic timestamp tagging | a shared synchronization reference | lab result release
""",
    "finance": """
treasury reconciliation | ledger postings | a bank callback was redelivered | two reserve entries were booked for one receipt | bank-reference exclusivity | bank references stable across callbacks | day-end close
expense settlement | invoice tax mappings | a regional tax table changed midway through a batch | expense records used stale withholding rules | immutable tax-table selection | a stated jurisdiction on each expense | statutory filing
reserve planning | cash buffers | a supplier changed its withdrawal schedule | the cash buffer did not cover the first settlement | forward settlement reconciliation | a confirmed bank settlement calendar | liquidity approval
revenue reporting | deferred revenue allocations | a classification sheet was restored | analysts categorized the same receipts under different periods | period-tagged journal locking | a close date approved by accounting | board pack release
""",
    "security": """
badge provisioning | temporary badge activations | a badge gateway replayed an import | duplicate access activations remained open overnight | nonce tracking per issuance event | durable issuance identifiers | building access review
key rotation | signing certificates | the rotation step failed halfway through | older gateways could no longer authenticate approved clients | overlapping key validity windows | a signed client compatibility inventory | production credential approval
evidence retention | audit evidence bundles | a storage migration reset retention attributes | several review exhibits became unavailable | retention-policy reconciliation | an independently captured retention manifest | compliance package approval
access recertification | entitlement attestations | an identity synchronization job dropped department fields | reviewers assigned responsibility to the wrong teams | ownership reconciliation against the directory | an authoritative department mapping | quarterly attestation
""",
    "operations": """
contact routing | routing assignments | the overflow queue reconnected | callbacks were assigned to multiple agents | atomic ownership assignment | a single reachable assignment store | shift staffing approval
facility scheduling | room reservations | a maintenance calendar was restored | blocked rooms were returned to the booking pool | calendar revision pinning | shared room IDs across calendars | weekend opening decision
service migration | service desk tickets | the intake routing rule changed | incident tickets reached an unstaffed queue | staged routing validation | two named owners on the escalation rota | service handoff
continuity drill | evacuation inventory records | an incident notification arrived after the cutoff | a recovery crew used an incomplete inventory | timestamped handoff checklists | synchronized incident clocks | continuity acceptance
""",
    "logistics": """
parcel sortation | sorter routing slips | a barcode scanner lost its cache | parcels went to obsolete lanes | manifest reconciliation before routing | barcode mappings pinned to a manifest revision | dispatch authorization
container intake | container check-in events | a berth scanner resent its buffer | two weighbridge assignments were created | container event deduplication | durable event IDs through scanner restarts | yard clearance
carrier booking | route reservations | a carrier withdrew its arrival slots | a transfer could no longer meet its cutoff | alternate carrier reservations | matching vehicle and loading restrictions | route release
cold-chain receiving | temperature handoff records | a transit logger stopped during unloading | receiving staff could not establish storage continuity | dual logger continuity checks | a calibrated independent logger | acceptance of the shipment
""",
    "healthcare administration": """
appointment administration | clinic booking confirmations | a notification gateway replayed a batch | duplicate confirmations consumed available scheduling slots | appointment-ID reservation fencing | a shared scheduling identifier across desks | clinic schedule publication
medical records administration | custodian transfer receipts | a document import lost the custodian field | administrators sent retention notices to the wrong office | required custodian validation | a published records-owner register | archive sign-off
clinic facilities | room allocation lists | the facilities calendar was restored from backup | the roster included a room closed for maintenance | revision check against the maintenance calendar | consistent facilities room identifiers | reception planning
staff scheduling | administrative shift assignments | one scheduling queue lagged during a changeover | two coordinators were booked for the same handoff | transactional rota updates | an assigned rota owner at each location | handoff staffing approval
""",
    "manufacturing": """
assembly inspection | end-of-line inspection tickets | a station repeated a completion signal | two inspection tickets were recorded for one assembly | sequence gating per assembly | a station counter that survives reboot | lot clearance
packaging line | packaging label batches | a label generator retained an obsolete recipe | cartons were labeled for the wrong market | recipe checksums on the label spool | an approved market recipe manifest | shipment release
machine scheduling | tool-change reservations | the line maintenance window was shortened | the new tool could not be qualified within the stop window | independent tool qualification slots | a staffed metrology bench on the reserve shift | production restart
materials planning | material bin reconciliations | a parts list changed after a work order was issued | operators drew from a superseded bin | bill-of-materials revision tokens | stable part numbers between warehouses | pre-build approval
""",
    "procurement": """
purchase intake | purchase request receipts | a supplier portal redelivered confirmation messages | two approvals reserved money for one requisition | idempotent requisition receipts | a supplier-provided immutable reference | commitment approval
bid scoring | bid comparison sheets | the scoring guide changed after workbook recovery | evaluators used inconsistent eligibility criteria | criteria revision reconciliation | an approved frozen scoring guide | selection committee review
supplier assurance | qualification packets | the supplier certificate expired during intake | the planned order failed intake assurance | certificate-expiry gating | certified supplier accounts linked to the register | vendor onboarding approval
contract renewal | renewal instruction records | a renewal approval arrived after the deadline | the receiving team used an obsolete rate schedule | signed rate-schedule verification | each renewal tied to the legal approval record | contract execution
""",
    "software development": """
release engineering | CI build attestations | a runner retried a build callback | duplicate evidence records bypassed an incomplete build | unique attestations per pipeline run | stable pipeline IDs across retries | release approval
database migration | schema change records | a migration stopped during a driver upgrade | workers diverged on the active schema revision | transactional migration fences | a replica health signal from each zone | cutover decision
API rollout | API client manifest entries | a dependency manifest reverted to an older revision | clients assumed a deprecated interface was still available | contract verification before tagging | a versioned client inventory | canary expansion
incident tooling | incident rule snapshots | a configuration push omitted a routing policy | wide-area alarms reached the wrong on-call team | scope validation during rollout | service ownership in the routing catalog | routing change approval
""",
}

DEV_DOMAINS = {
    "theater administration": """
scenery catalog | rigging bay tickets | a scenery lift controller resent a movement record | two crews believed they owned the same bay | movement-ID reservation | protected movement identifiers | backstage handover
tour operations | touring load lists | the venue plan changed after the packing notice | parts arrived without suitable loading space | venue-specific clearance verification | an approved venue load envelope | tour dispatch
lighting checkout | cue test results | the console reloaded an archived patch | a rehearsal used the wrong room cues | checksum comparison on every cue export | an independently reviewed cue patch | technical rehearsal approval
archive scheduling | rehearsal recording bookings | the studio calendar restored an old grant | duplicate recordings were scheduled | studio slot authorization | an auditable reservation owner | recording authorization
""",
    "water utilities": """
meter exchange | district meter work orders | a field gateway uploaded the same change twice | two exchange crews were routed to one property | one work order per district meter | district meter IDs retained after replacement | field dispatch
storm gate monitoring | gate-position logs | a barrier controller switched clocks | crews compared gate readings from different tidal windows | reference-clock tagging | a shared clock at all barrier stations | flood response review
reservoir intake | sampling handover records | a sampling roster was rolled back | staff missed a scheduled intake check | roster change reconciliation | a verified handover owner at each reservoir | intake approval
pump allocation | pump reservation approvals | a generator inspection closed the standby unit | the maintenance plan had no reserve pump | separate availability confirmation | a confirmed independent power feed | maintenance authorization
""",
}

TEST_DOMAINS = {
    "publishing archives": """
folio digitization | folio capture sheets | a scanning bench restarted before its checkpoint | archivists bound the same scanned leaves twice | unique volume-page controls | stable page identifiers before binding | accession publication
rights clearance | illustration usage releases | a license worksheet was restored on the day of release | the editor used a superseded distribution territory | license-version cross-check | an authoritative rights ledger | edition distribution approval
preservation packing | rarities quarantine registers | a conservation enclosure changed after measuring it | the object did not fit the isolation rack | independent enclosure fit verification | verified current enclosure dimensions | conservation intake
editorial corrections | erratum circulation records | the proof dispatch cache reset | an outstanding correction was sent to the wrong branch | matching proof digests to branch ownership | a published remote proof inventory | corrected print order
""",
    "marine research": """
buoy recovery | telemetry reel labels | a surface relay lost its label sequence | the deck crew attached two labels to the wrong reel | relay-sequence validation | an independently kept reel serial list | vessel data sign-off
habitat survey | transect position checkpoints | the survey vessel switched positioning hardware mid-run | repeated samples were mapped onto the wrong transect | position-source provenance tagging | a surveyed calibration marker at each transect | habitat map release
mooring operations | winch assignment notes | tide access changed while a winch was under inspection | the crew lost the planned mooring slot | spare berth authorization | an independently cleared deployment window | dive schedule approval
sample curation | sediment handover receipts | a handover manifest rolled back at the field station | two storage rooms accepted the same sample submission | specimen ownership fencing | a consistent sample identifier across stations | repository intake
""",
}
