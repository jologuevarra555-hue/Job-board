from . import (ahs_careers, assembly_ab, beaumont_jazzhr, camh_oracle, cfseu_wordpress, gc_jobs, bissell_wordpress, calgary_peoplesoft, edmonton_phenom, goa_successfactors, grandeprairie_listing,
               job_board_api, schema_jobs, strathcona_careers, vpd_civilian, workday, sf_rmk, njoyn, avanti_listing, phenom, peoplesoft_cg, dayforce,
               peoplesoft_classic, sf_classic_links, bamboohr, jobvite, avature, adp_wfn,
               cornerstone, taleo_business, brassring, city_pages, brantford_json, university_affairs, job_bank, hiring_platform, abmunis, municipal_network, taleo_classic, own_pages, easyapply)

ADAPTERS = {"vpd_civilian": vpd_civilian, "edmonton_phenom": edmonton_phenom,
            "goa_successfactors": goa_successfactors, "calgary_peoplesoft": calgary_peoplesoft,
            "bissell_wordpress": bissell_wordpress, "strathcona_careers": strathcona_careers,
            "beaumont_jazzhr": beaumont_jazzhr, "grandeprairie_listing": grandeprairie_listing,
            "job_board_api": job_board_api, "schema_jobs": schema_jobs,
            "cfseu_wordpress": cfseu_wordpress, "assembly_ab": assembly_ab, "ahs_careers": ahs_careers,
            "camh_oracle": camh_oracle, "gc_jobs": gc_jobs, "workday": workday, "sf_rmk": sf_rmk, "njoyn": njoyn,
            "avanti_listing": avanti_listing, "phenom": phenom, "peoplesoft_cg": peoplesoft_cg, "dayforce": dayforce,
            "peoplesoft_classic": peoplesoft_classic,
            "sf_classic_links": sf_classic_links,
            "bamboohr": bamboohr, "jobvite": jobvite, "avature": avature, "adp_wfn": adp_wfn,
            "cornerstone": cornerstone, "taleo_business": taleo_business,
            "brassring": brassring, "city_pages": city_pages,
            "brantford_json": brantford_json, "university_affairs": university_affairs,
            "job_bank": job_bank, "hiring_platform": hiring_platform,
            "abmunis": abmunis, "municipal_network": municipal_network, "taleo_classic": taleo_classic,
            "own_pages": own_pages, "easyapply": easyapply}

# careers sites with a reader of their own, on lines of their own: chats adding readers at the same time collide less
from . import amazon_jobs, apple_jobs   # noqa: E402

ADAPTERS.update(amazon_jobs=amazon_jobs, apple_jobs=apple_jobs)

from . import avanti_plus, one_page, pdf_list, pinpoint   # noqa: E402

ADAPTERS.update(avanti_plus=avanti_plus, one_page=one_page, pdf_list=pdf_list, pinpoint=pinpoint)

from . import ashby_pages, cadient_jobs   # noqa: E402

ADAPTERS.update(ashby_pages=ashby_pages, cadient_jobs=cadient_jobs)

from . import paradox_jobs, smartrecruiters, talentbrew   # noqa: E402

ADAPTERS.update(paradox_jobs=paradox_jobs, smartrecruiters=smartrecruiters, talentbrew=talentbrew)

from . import talcura   # noqa: E402

ADAPTERS.update(talcura=talcura)

from . import civicplus, manitoba, newfoundland, prevueaps, scout_talent, ukg_jobs   # noqa: E402  (chat 5: governments and towns)

ADAPTERS.update(civicplus=civicplus, manitoba=manitoba, newfoundland=newfoundland, prevueaps=prevueaps, scout_talent=scout_talent,
                ukg_jobs=ukg_jobs)
