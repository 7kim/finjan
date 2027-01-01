import { BarsIcon, ChatIcon, CupIcon, Gem, ListIcon, MachineIcon } from "@/components/icons";
import { type Tab, TABS } from "@/route";
import { useWords } from "@/words";

const ICONS = {
  brew: CupIcon,
  recipes: ListIcon,
  gahwaji: ChatIcon,
  cups: BarsIcon,
  machine: MachineIcon,
};

export function TabBar({ open }: { open: Tab }) {
  const { t } = useWords();
  return (
    <nav
      aria-label={t("tab.label")}
      className="border-t bg-nav-fill pb-[max(0.875rem,env(safe-area-inset-bottom))]"
    >
      <ul className="mx-auto grid max-w-[480px] grid-cols-5">
        {TABS.map((tab) => {
          const Icon = ICONS[tab];
          return (
            <li key={tab}>
              <a
                href={`#${tab}`}
                aria-current={tab === open ? "page" : undefined}
                className="group flex h-[72px] flex-col items-center justify-center gap-[3px] text-[13px] font-medium text-muted-foreground outline-none focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-ring active:opacity-70 aria-[current=page]:font-semibold aria-[current=page]:text-primary"
              >
                <Gem className="invisible size-2 group-aria-[current=page]:visible" />
                <Icon className="size-[25px]" />
                {t(`tab.${tab}`)}
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
