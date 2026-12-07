import { useState } from "react";
import { motion } from "framer-motion";
import { TAP_SPRING } from "../../constants";
import { useMembers, useCreateMember, useUpdateMember, useDeleteMember, useUploadAvatar } from "../../hooks/useMembers";
import { useBins, useCreateBin, useUpdateBin, useDeleteBin, useBinSettings, useUpdateBinSettings } from "../../hooks/useBins";
import { PageHeader, Card, Button, EmptyState } from "../../components";
import MemberModal from "./MemberModal";
import MemberList from "./MemberList";
import BinModal from "./BinModal";
import BinList from "./BinList";
import EmailSettings from "./EmailSettings";
import IdleSettings from "./IdleSettings";
import { toDateKey, parseLocalDate, addDays, nextCollectionDate, weekLabel, upcomingWeekLabel, formatShortDate } from "../dashboard/binDates";
import type { CreateBinPayload } from "../../api/bins";
import type { Member, Bin } from "../../types";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function SettingsPage() {
  const { data: members = [] } = useMembers();
  const createMember = useCreateMember();
  const updateMember = useUpdateMember();
  const deleteMember = useDeleteMember();
  const uploadAvatar = useUploadAvatar();
  const [addMemberOpen, setAddMemberOpen] = useState(false);
  const [editingMember, setEditingMember] = useState<Member | null>(null);

  const { data: bins = [] } = useBins();
  const { data: binSettings } = useBinSettings();
  const createBin = useCreateBin();
  const updateBin = useUpdateBin();
  const deleteBin = useDeleteBin();
  const updateBinSettings = useUpdateBinSettings();
  const [addBinOpen, setAddBinOpen] = useState(false);
  const [editingBin, setEditingBin] = useState<Bin | null>(null);

  const nextCollection = binSettings ? nextCollectionDate(binSettings.collection_weekday) : null;
  const upcomingWeek = upcomingWeekLabel(binSettings);

  function handleCreateMember(name: string, colour: string, avatar?: File) {
    createMember.mutate({ name, colour }, {
      onSuccess: (member) => {
        if (avatar) {
          uploadAvatar.mutate({ id: member.id, file: avatar });
        }
        setAddMemberOpen(false);
      },
    });
  }

  function handleEditMember(name: string, colour: string) {
    if (!editingMember) return;
    updateMember.mutate(
      { id: editingMember.id, data: { name, colour } },
      { onSuccess: () => setEditingMember(null) },
    );
  }

  function handleCreateBin(data: CreateBinPayload) {
    createBin.mutate(data, {
      onSuccess: () => setAddBinOpen(false),
    });
  }

  function handleEditBin(data: CreateBinPayload) {
    if (!editingBin) return;
    updateBin.mutate(
      { id: editingBin.id, data },
      { onSuccess: () => setEditingBin(null) },
    );
  }

  // First pick anchors Week A on the next collection. Later picks shift week_a_date by a week when needed,
  // so bins set to "This week" stay on the next collection after the day changes.
  function handleSelectCollectionDay(weekday: number) {
    if (binSettings === undefined || binSettings?.collection_weekday === weekday) return;
    if (binSettings === null) {
      updateBinSettings.mutate({ collection_weekday: weekday, week_a_date: toDateKey(nextCollectionDate(weekday)) });
      return;
    }
    const weekADate = parseLocalDate(binSettings.week_a_date);
    const sameWeek = weekLabel(nextCollectionDate(weekday), weekADate) === upcomingWeek;
    updateBinSettings.mutate({
      collection_weekday: weekday,
      week_a_date: sameWeek ? binSettings.week_a_date : toDateKey(addDays(weekADate, 7)),
    });
  }

  return (
    <div>
      <PageHeader title="Settings" />

      <div className="space-y-4">
        <Card title="Household Members">
          {members.length === 0 ? (
            <EmptyState
              message="No members yet. Add your first member."
              action={<Button onClick={() => setAddMemberOpen(true)}>Add Member</Button>}
            />
          ) : (
            <div className="space-y-4">
              <MemberList
                members={members}
                onEdit={(member) => setEditingMember(member)}
                onDelete={(id) => deleteMember.mutate(id)}
              />
              <Button fullWidth onClick={() => setAddMemberOpen(true)}>Add Member</Button>
            </div>
          )}
        </Card>

        <Card title="Bin Collection">
          <div className="space-y-5">
            <div>
              <label className="block text-sm font-medium mb-2 text-text-muted">
                Collection day
              </label>
              <div className="flex gap-1.5 sm:gap-2">
                {WEEKDAYS.map((day, index) => {
                  const selected = binSettings?.collection_weekday === index;
                  return (
                    <motion.button
                      key={day}
                      type="button"
                      whileTap={{ scale: 0.9 }}
                      transition={TAP_SPRING}
                      onClick={() => handleSelectCollectionDay(index)}
                      aria-pressed={selected}
                      className={`flex-1 min-w-0 min-h-[48px] rounded-xl border text-base transition-colors ${
                        selected
                          ? "border-primary bg-primary text-white font-semibold"
                          : "border-border text-text-muted"
                      }`}
                    >
                      {day}
                    </motion.button>
                  );
                })}
              </div>
              {binSettings === null && (
                <p className="text-sm text-text-muted mt-2">
                  Choose the day your bins are collected.
                </p>
              )}
              {nextCollection && (
                <p className="text-sm text-text-muted mt-2">
                  Next collection: {formatShortDate(toDateKey(nextCollection))}
                </p>
              )}
            </div>

            {bins.length === 0 ? (
              <EmptyState
                message="No bins yet. Add your first bin."
                action={<Button onClick={() => setAddBinOpen(true)}>Add Bin</Button>}
              />
            ) : (
              <div className="space-y-4">
                <BinList
                  bins={bins}
                  upcomingWeek={upcomingWeek}
                  onEdit={(bin) => setEditingBin(bin)}
                  onDelete={(id) => deleteBin.mutate(id)}
                />
                <Button fullWidth onClick={() => setAddBinOpen(true)}>Add Bin</Button>
              </div>
            )}
          </div>
        </Card>

        <IdleSettings />

        <EmailSettings />
      </div>

      <p className="text-center text-sm text-text-muted mt-8">
        HomeOS v1.5
      </p>

      <MemberModal
        open={addMemberOpen || editingMember !== null}
        member={editingMember}
        onClose={() => { setAddMemberOpen(false); setEditingMember(null); }}
        onSave={editingMember ? handleEditMember : handleCreateMember}
      />

      <BinModal
        open={addBinOpen || editingBin !== null}
        bin={editingBin}
        upcomingWeek={upcomingWeek}
        onClose={() => { setAddBinOpen(false); setEditingBin(null); }}
        onSave={editingBin ? handleEditBin : handleCreateBin}
      />
    </div>
  );
}
