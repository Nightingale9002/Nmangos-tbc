"""Apply the arena reset and client movement preconditions to the original auto87 generator."""
from pathlib import Path
patch=r'''
 exact('        return a && a->IsInWorld() && a->GetPlayerbotAI() && !a->GetPlayerbotAI()->IsJumping()', """        if (a && (a->GetMover()!=a || a->IsRooted())) {
            if (std::getenv("S1_RESET_TRACE"))
                std::printf("[ARCONTROL] %u %u %u\\n",a->GetGUIDLow(),unsigned(a->GetMover()!=a),unsigned(a->IsRooted()));
            return false;
        }
        return a && a->IsInWorld() && a->GetPlayerbotAI() && !a->GetPlayerbotAI()->IsJumping()""")
 exact('        if(ok)++accepted;else ++rejected;', """        if(ok)++accepted;else {
            ++rejected;
            std::printf("[ARREJECT] %u %u %u %u %.6f %.6f %.6f %u %u\\n",a->GetGUIDLow(),unsigned(op),flags,
                uint32(a->m_movementInfo.GetMovementFlags()),a->GetPositionX()-p.x,a->GetPositionY()-p.y,
                a->GetOrientation()-p.o,unsigned(a->GetMover()!=a),unsigned(a->IsRooted()));
        }""")
 exact('                a->UpdateAllStats();', """                // Reversing percentage auras can leave a few float ULPs at integer boundaries.
                // Keep the original native factors only when the same loadout is restored.
                struct OpeningFactor { float value=0.f; bool seen=false; };
                static OpeningFactor factors[4][4][2];
                unsigned m=0;
                for (auto mod : {UNIT_MOD_STAT_STAMINA,UNIT_MOD_STAT_INTELLECT,UNIT_MOD_HEALTH,UNIT_MOD_MANA}) {
                    unsigned k=0;
                    for (auto mode : {BASE_PCT,TOTAL_PCT}) {
                        auto& ref=factors[i][m][k++];
                        float v=a->GetModifierValue(mod,mode);
                        if (!ref.seen) { ref.value=v; ref.seen=true; }
                        if (std::getenv("S1_RESET_TRACE") && ref.value!=v)
                            std::printf("[ARMOD] %u %u %u %.9g %.9g\\n",i,unsigned(mod),unsigned(mode),ref.value,v);
                        if (ref.value!=v && std::abs(v-ref.value)<=0.000001f)
                            a->SetModifierValue(mod,mode,ref.value);
                    }
                    ++m;
                }
                a->UpdateAllStats();
                if (std::getenv("S1_RESET_TRACE"))
                    std::printf("[ARSTAT] %u %.9g %.9g %u %u\\n",i,a->GetTotalStatValue(STAT_STAMINA),a->GetTotalStatValue(STAT_INTELLECT),a->GetMaxHealth(),a->GetMaxPower(POWER_MANA));""")
 exact('return {id,entry,entry&&!SpellMgr',"""if(entry){
                if(id==2154 || id==7267 || id==6603)return {id,entry,false};
                for(unsigned j=0;j<3;++j)
                    if(entry->Effect[j]==SPELL_EFFECT_SKILL || entry->Effect[j]==SPELL_EFFECT_TRADE_SKILL)return {id,entry,false};
            }
            return {id,entry,entry&&!SpellMgr""")
 exact('if(ai::botmove::LabKeys::Available(a))menu.push_back(120);','if(!cast && ai::botmove::LabKeys::Available(a))menu.push_back(120);')
 exact('                uint32 code=choose(menu),op=code/10,k=code%10;', '')
 exact('if(!eating && t>=nextKeys[i]',"""uint32 code=choose(menu),op=code/10,k=code%10;
                auto selected=op>100?sSpellTemplate.LookupEntry<SpellEntry>(op-100):nullptr;
                bool hold=cast || (selected && (IsChanneledSpell(selected)||GetSpellCastTime(selected,a)>0));
                if(hold && keys[i].dir)keys[i].Set(a,0,0);
                if(!hold && !eating && t>=nextKeys[i]""")
'''
code=Path('s1auto87_build.py').read_text()
assert code.count("exec(compile(s,'build-maps'")==1
code=code.replace("exec(compile(s,'build-maps'", """s=s.replace('phaseS1-auto87','phaseS1-reset94')
i=s.index(' h.write_bytes')
s=s[:i]+patch+s[i:]
exec(compile(s,'build-maps'""")
exec(compile(code,'auto87','exec'))
