/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify it
 * under the terms of the GNU General Public License version 2 or later.
 */

#ifndef MANGOS_SQLSTORAGEINDEX_H
#define MANGOS_SQLSTORAGEINDEX_H

#include <cassert>
#include <cstdint>
#include <memory>
#include <vector>

// Dense tables keep a direct pointer array. Sparse tables allocate pointer pages
// only for IDs present in the table, without changing record addresses or IDs.
class SQLStorageIndex
{
    public:
        void Reset(std::uint32_t maxEntry, std::uint32_t recordCount)
        {
            Clear();
            // Keep direct lookups for common, moderately sparse stores such as
            // spells. Paging is reserved for tables with over 98% empty IDs.
            if (maxEntry > PageSize && std::uint64_t(maxEntry) > std::uint64_t(recordCount) * 64)
                m_pages.resize((std::uint64_t(maxEntry) + PageSize - 1) / PageSize);
            else if (maxEntry)
                m_dense.reset(new char*[maxEntry]());
            m_limit = maxEntry;
        }

        char* Lookup(std::uint32_t id) const
        {
            if (id >= m_limit)
                return nullptr;
            if (m_dense)
                return m_dense[id];
            auto const& page = m_pages[id >> PageBits];
            return page ? page[id & (PageSize - 1)] : nullptr;
        }

        void Set(std::uint32_t id, char* record)
        {
            assert(id < m_limit);
            if (m_dense)
                m_dense[id] = record;
            else
            {
                auto& page = m_pages[id >> PageBits];
                if (!page)
                    page.reset(new char*[PageSize]());
                page[id & (PageSize - 1)] = record;
            }
        }

        void Erase(std::uint32_t id)
        {
            if (id >= m_limit)
                return;
            if (m_dense)
                m_dense[id] = nullptr;
            else if (auto& page = m_pages[id >> PageBits])
                page[id & (PageSize - 1)] = nullptr;
        }

        void Clear()
        {
            m_limit = 0;
            m_dense.reset();
            std::vector<Page>().swap(m_pages);
        }

    private:
        static constexpr std::uint32_t PageBits = 10;
        static constexpr std::uint32_t PageSize = 1u << PageBits;
        using Page = std::unique_ptr<char*[]>;
        std::uint32_t m_limit = 0;
        std::unique_ptr<char*[]> m_dense;
        std::vector<Page> m_pages;
};

#endif
