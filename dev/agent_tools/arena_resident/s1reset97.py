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
 exact('if(!hold && !eating && t>=nextKeys[i]','if(!hold && !eating && code!=Meal::Eat')
 exact('                    nextKeys[i]=t+1000;', '')
 exact('                    auto dir=choose(dirs),turn=choose(turns);',"""                    // Joint policy P(action|state) P(facing|state,action) P(keys|state,action,facing).
                    // Only movement heads use the conditional view. Keep absolute position and terrain.
                    auto original95=x;
                    bool aimed=selected || (op>=6 && op<=11);
                    unsigned slot95=aimed?k%4:0;
                    x[4]=float(code==120)-float(op==6);
                    x[5]=float(selected!=nullptr);
                    x[15]=aimed?(slot95==1?-1.f:float(slot95>=2)):0.f;
                    x[16]=slot95==2?1.f:(slot95==3?-1.f:0.f);
                    auto turn=choose(turns);
                    TraceLine face95(t,i,x);
                    float angle95=turn>=213?a->GetAngle(target[turn-211])-a->GetOrientation():float(int(turn)-211)*M_PI_F*.25f;
                    x[3]=std::sin(angle95);
                    x[4]=std::cos(angle95);
                    x[5]=selected?1.f:(op==6?-1.f:(code==120?.5f:0.f));
                    auto dir=choose(dirs);
                    TraceLine move95(t,i,x);
                    x=original95;""")
 exact('trace.emit(dirs,dir,true);trace.emit(turns,turn,true);','move95.emit(dirs,dir,true);face95.emit(turns,turn,true);')
 exact('next=t+500;++lab.tick;', 'next=t+(check?500:200);++lab.tick;')
 factory97='src/modules/PlayerBots/playerbot/PlayerbotFactory.cpp'
 q97=src/factory97
 if factory97 not in saved:
  saved[factory97]=q97.read_bytes()
  files.add(factory97)
 src97=q97.read_bytes()
 for a97,b97 in [(b'66 ? 20749u',b'66 ? (std::getenv("S1_SCORPID97") ? 21864u : 20749u)'),
   (b'pet->GetCreatureInfo()->Family != 27)',b'pet->GetCreatureInfo()->Family != 27 && !(std::getenv("S1_SCORPID97") && pet->GetEntry()==21864))'),
   (b'uint32 const breath = level >= 60 ?',b'uint32 const breath = pet->GetEntry()==21864 ? 27060u : level >= 60 ?')]:
  assert src97.count(a97)==1,a97
  src97=src97.replace(a97,b97)
 q97.write_bytes(src97)
 exact('                    uint32 ammo=a->GetUInt32Value(PLAYER_AMMO_ID);',"""                    std::printf("[ARBUILD97] %u %u %u %u %u %u %u %u %u %u\\n",i,unsigned(a->HasSpell(19503)),unsigned(a->HasActiveSpell(19503)),unsigned(a->HasActiveSpell(34490)),unsigned(a->HasActiveSpell(19263)),unsigned(a->HasActiveSpell(27065)),unsigned(pet?pet->GetEntry():0),unsigned(pet && pet->HasSpell(27060)),unsigned(pet && pet->HasSpell(25012)),unsigned(pet?pet->GetLevel():0));
                    uint32 ammo=a->GetUInt32Value(PLAYER_AMMO_ID);""")
'''
code=Path('s1auto87_build.py').read_text()
assert code.count("exec(compile(s,'build-maps'")==1
code=code.replace("exec(compile(s,'build-maps'", """s=s.replace('phaseS1-auto87','phaseS1-reset97')
i=s.index(' h.write_bytes')
s=s[:i]+patch+s[i:]
exec(compile(s,'build-maps'""")
exec(compile(code,'auto87','exec'))
